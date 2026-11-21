from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.db import transaction
from .models import ClassLevel, Section, Subject, ClassSubject
from .forms import ClassLevelForm, SectionForm, SubjectForm, ClassSubjectForm, PromotionFilterForm
from students.models import Student, StudentEnrollment
from examinations.models import StudentMark
from accounts.decorators import admin_required

@login_required
def class_list(request):
    classes = ClassLevel.objects.prefetch_related('sections', 'class_subjects__subject').order_by('numeric_order')
    class_form = ClassLevelForm()
    section_form = SectionForm()

    if request.method == 'POST':
        action = request.POST.get('action')
        if action == 'add_class':
            class_form = ClassLevelForm(request.POST)
            if class_form.is_valid():
                class_form.save()
                messages.success(request, f"Class '{class_form.cleaned_data['name']}' created successfully!")
                return redirect('class_list')
        elif action == 'add_section':
            section_form = SectionForm(request.POST)
            if section_form.is_valid():
                sec = section_form.save()
                messages.success(request, f"Section '{sec.name}' added to {sec.class_level.name}!")
                return redirect('class_list')

    # Calculate student count per class for the current session
    class_data = []
    for cl in classes:
        student_count = StudentEnrollment.objects.filter(class_level=cl).count()
        class_data.append({
            'class_level': cl,
            'sections': cl.sections.all(),
            'subjects': cl.class_subjects.select_related('subject', 'teacher').all(),
            'student_count': student_count,
        })

    context = {
        'class_data': class_data,
        'class_form': class_form,
        'section_form': section_form,
    }
    return render(request, 'academics/class_list.html', context)


@login_required
def subject_list(request):
    subjects = Subject.objects.all().order_by('name')
    form = SubjectForm()

    if request.method == 'POST':
        form = SubjectForm(request.POST)
        if form.is_valid():
            sub = form.save()
            messages.success(request, f"Subject '{sub.name} ({sub.code})' added successfully!")
            return redirect('subject_list')

    context = {
        'subjects': subjects,
        'form': form,
    }
    return render(request, 'academics/subject_list.html', context)


@login_required
def subject_assignment_list(request):
    assignments = ClassSubject.objects.select_related('class_level', 'section', 'subject', 'teacher').order_by('class_level__numeric_order', 'subject__name')
    form = ClassSubjectForm()

    if request.method == 'POST':
        form = ClassSubjectForm(request.POST)
        if form.is_valid():
            cs = form.save()
            teacher_name = cs.teacher.get_full_name() or cs.teacher.username if cs.teacher else "Unassigned"
            messages.success(request, f"Assigned '{cs.subject.name}' ({cs.class_level.name}) to {teacher_name}!")
            return redirect('subject_assignment_list')

    context = {
        'assignments': assignments,
        'form': form,
    }
    return render(request, 'academics/assignment_list.html', context)


@login_required
def delete_assignment(request, assignment_id):
    assignment = get_object_or_404(ClassSubject, id=assignment_id)
    name = f"{assignment.class_level.name} - {assignment.subject.name}"
    assignment.delete()
    messages.success(request, f"Assignment for '{name}' was removed.")
    return redirect('subject_assignment_list')


@login_required
@admin_required
def student_promotion(request):
    form = PromotionFilterForm(request.GET or None)
    student_rows = []
    to_sections = []
    from_sections = []
    from_session = None
    from_class = None
    from_section = None
    to_session = None
    to_class = None
    to_section = None

    if form.is_valid():
        from_session = form.cleaned_data['from_session']
        from_class = form.cleaned_data['from_class']
        from_section = form.cleaned_data.get('from_section')
        to_session = form.cleaned_data['to_session']
        to_class = form.cleaned_data['to_class']
        to_section = form.cleaned_data.get('to_section')

        to_sections = list(to_class.sections.all())
        from_sections = list(from_class.sections.all())
        default_target_section = to_section or (to_sections[0] if to_sections else None)

        enrollments = StudentEnrollment.objects.filter(
            session=from_session,
            class_level=from_class
        )
        if from_section:
            enrollments = enrollments.filter(section=from_section)

        enrollments = enrollments.select_related('student', 'class_level', 'section').order_by('section__name', 'roll_number')

        existing_targets = {
            e.student_id: e for e in StudentEnrollment.objects.filter(
                session=to_session,
                student__in=[e.student for e in enrollments]
            ).select_related('class_level', 'section')
        }

        # Handle POST: Execute the promotion
        if request.method == 'POST':
            promoted_count = 0
            retained_count = 0
            graduated_count = 0

            with transaction.atomic():
                for enr in enrollments:
                    st_id = enr.student.id
                    selected_action = request.POST.get(f'action_{st_id}', 'PROMOTE')
                    target_sec_id = request.POST.get(f'section_{st_id}')
                    roll_str = request.POST.get(f'roll_{st_id}', '').strip()

                    try:
                        roll_num = int(roll_str) if roll_str and roll_str.isdigit() else enr.roll_number
                    except ValueError:
                        roll_num = enr.roll_number

                    target_sec = None
                    if target_sec_id and target_sec_id.isdigit():
                        target_sec = Section.objects.filter(id=int(target_sec_id)).first()

                    if not target_sec:
                        target_sec = default_target_section or enr.section

                    if selected_action == 'PROMOTE':
                        StudentEnrollment.objects.update_or_create(
                            student=enr.student,
                            session=to_session,
                            defaults={
                                'class_level': to_class,
                                'section': target_sec,
                                'roll_number': roll_num
                            }
                        )
                        promoted_count += 1
                    elif selected_action == 'RETAIN':
                        retain_sec = target_sec if target_sec and target_sec.class_level == from_class else enr.section
                        StudentEnrollment.objects.update_or_create(
                            student=enr.student,
                            session=to_session,
                            defaults={
                                'class_level': from_class,
                                'section': retain_sec,
                                'roll_number': roll_num
                            }
                        )
                        retained_count += 1
                    elif selected_action == 'GRADUATE':
                        enr.student.is_active = False
                        enr.student.save()
                        graduated_count += 1

            messages.success(
                request,
                f"Academic Transition Executed: {promoted_count} students promoted to {to_class.name}, "
                f"{retained_count} retained in {from_class.name}, {graduated_count} marked graduated."
            )
            existing_targets = {
                e.student_id: e for e in StudentEnrollment.objects.filter(
                    session=to_session,
                    student__in=[e.student for e in enrollments]
                ).select_related('class_level', 'section')
            }

        # Build table display rows
        for enr in enrollments:
            marks = StudentMark.objects.filter(student=enr.student, exam_subject__exam__session=from_session)
            total_obt = sum(m.marks_obtained for m in marks if not m.is_absent)
            total_full = sum(m.exam_subject.full_marks for m in marks)
            pct = round((float(total_obt) / float(total_full) * 100), 1) if total_full > 0 else None
            has_failed = any(not m.is_passed for m in marks) if marks.exists() else False

            target_enr = existing_targets.get(enr.student.id)
            default_action = 'PROMOTE'
            if target_enr:
                if target_enr.class_level == from_class:
                    default_action = 'RETAIN'
                else:
                    default_action = 'PROMOTE'
            elif has_failed:
                default_action = 'RETAIN'

            student_rows.append({
                'enrollment': enr,
                'student': enr.student,
                'existing_target': target_enr,
                'marks_count': marks.count(),
                'overall_pct': pct,
                'has_failed': has_failed,
                'default_action': default_action,
                'default_roll': target_enr.roll_number if target_enr else enr.roll_number,
                'selected_section_id': target_enr.section_id if target_enr else (default_target_section.id if default_target_section else None),
            })

    context = {
        'form': form,
        'student_rows': student_rows,
        'from_session': from_session,
        'from_class': from_class,
        'from_section': from_section,
        'to_session': to_session,
        'to_class': to_class,
        'to_section': to_section,
        'to_sections': to_sections,
        'from_sections': from_sections,
    }
    return render(request, 'academics/promotion.html', context)
