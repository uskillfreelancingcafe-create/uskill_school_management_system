import json
from django.shortcuts import render, redirect, get_object_or_404
from django.urls import reverse
from django.http import JsonResponse
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.db import transaction
from .models import ClassLevel, Section, Subject, ClassSubject, ClassPeriod, TimetableEntry
from .utils import get_class_sections_map
from core.models import get_tenant_school_filter
from .forms import (
    ClassLevelForm, SectionForm, SubjectForm, ClassSubjectForm,
    PromotionFilterForm, ClassPeriodForm, TimetableEntryForm, TimetableFilterForm,
    SUBJECT_GROUP_CHOICES,
)
from students.models import Student, StudentEnrollment
from examinations.models import Exam, StudentMark
from accounts.decorators import admin_required, teacher_required

@login_required
@teacher_required
def class_list(request):
    school = getattr(request, 'school', None)
    is_admin_user = bool(request.user.is_superuser or getattr(request.user, 'is_school_admin', False))
    classes = ClassLevel.objects.filter(get_tenant_school_filter(school)).prefetch_related('sections', 'class_subjects__subject').order_by('numeric_order')
    class_form = ClassLevelForm()
    section_form = SectionForm(school=school)

    if request.method == 'POST':
        action = request.POST.get('action')
        if action == 'add_class':
            class_form = ClassLevelForm(request.POST)
            if class_form.is_valid():
                cl = class_form.save(commit=False)
                if school and not cl.school_id:
                    cl.school = school
                cl.save()
                messages.success(request, f"Class '{class_form.cleaned_data['name']}' created successfully!")
                return redirect('class_list')
        elif action == 'add_section':
            section_form = SectionForm(request.POST, school=school)
            if section_form.is_valid():
                sec = section_form.save()
                messages.success(request, f"Section '{sec.name}' added to {sec.class_level.name}!")
                return redirect('class_list')
        elif action == 'update_class_absence_fine':
            if not is_admin_user:
                messages.error(request, "Only School Administrators can update class absence fines.")
                return redirect('class_list')
            from decimal import Decimal
            class_id = request.POST.get('class_id')
            cl = get_object_or_404(ClassLevel.objects.filter(get_tenant_school_filter(school)), id=class_id)
            raw_rate = (request.POST.get('absence_fine_per_day') or '').strip()
            try:
                new_rate = Decimal(raw_rate)
                if new_rate < Decimal('0.00'):
                    raise ValueError("Negative rate")
                cl.absence_fine_per_day = new_rate.quantize(Decimal('0.01'))
                cl.save(update_fields=['absence_fine_per_day'])
                messages.success(request, f"Updated absence fine for {cl.name} to ৳{cl.absence_fine_per_day:,.2f} per absent day!")
            except Exception:
                messages.error(request, "Please enter a valid non-negative daily absence fine amount.")
            return redirect('class_list')

    # Calculate student count per class for the current session
    class_data = []
    for cl in classes:
        student_count = StudentEnrollment.objects.filter(get_tenant_school_filter(school, prefix='student__'), class_level=cl).count()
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
        'is_admin_user': is_admin_user,
    }
    return render(request, 'academics/class_list.html', context)


@login_required
@teacher_required
def subject_list(request):
    school = getattr(request, 'school', None)
    is_admin_user = bool(request.user.is_superuser or getattr(request.user, 'is_school_admin', False))
    classes = ClassLevel.objects.filter(get_tenant_school_filter(school)).order_by('numeric_order')

    form = SubjectForm(school=school)
    if request.method == 'POST':
        if not is_admin_user:
            messages.error(request, "Only School Administrators can add or seed curriculum subjects.")
            return redirect('subject_list')

        action = request.POST.get('action', 'create_subject')
        if action == 'seed_nctb':
            from .services import seed_nctb_subjects_for_school
            count = seed_nctb_subjects_for_school(school=school)
            messages.success(request, f"Successfully configured {count} standard NCTB subjects and mark schemes!")
            return redirect('subject_list')

        form = SubjectForm(request.POST, school=school)
        if form.is_valid():
            sub = form.save(commit=False)
            if school and not sub.school_id:
                sub.school = school
            sub.save()
            form.save_m2m()
            messages.success(request, f"Subject '{sub.name} ({sub.code})' added successfully!")
            return redirect('subject_list')
        else:
            err_msg = '; '.join([f"{k}: {', '.join(v)}" for k, v in form.errors.items()])
            messages.error(request, f"Could not save subject: {err_msg}")

    class_filter = request.GET.get('class_level', '').strip()
    group_filter = request.GET.get('group', '').strip()
    search_query = request.GET.get('q', '').strip()

    subjects_qs = Subject.objects.filter(get_tenant_school_filter(school)).prefetch_related('classes').order_by('name')
    if class_filter.isdigit():
        subjects_qs = subjects_qs.filter(classes__id=int(class_filter))
    if group_filter:
        subjects_qs = subjects_qs.filter(group=group_filter)
    if search_query:
        from django.db.models import Q
        subjects_qs = subjects_qs.filter(Q(name__icontains=search_query) | Q(code__icontains=search_query))

    subjects = list(subjects_qs.distinct())
    from examinations.models import get_combined_subject_type

    subject_rows = []
    for sub in subjects:
        sub_classes = sorted(sub.classes.all(), key=lambda c: (c.numeric_order, c.name))
        combined_info = get_combined_subject_type(sub.code, sub.name)
        combined_tag = None
        if combined_info:
            combined_tag = 'BAN' if combined_info[0] == 'BANGLA' else 'ENG'
        subject_rows.append({
            'subject': sub,
            'classes': sub_classes,
            'class_ids_json': json.dumps([c.id for c in sub_classes]),
            'combined_tag': combined_tag,
            'full_marks_display': int(sub.full_marks) if sub.full_marks % 1 == 0 else sub.full_marks,
            'pass_marks_display': int(sub.pass_marks) if sub.pass_marks % 1 == 0 else sub.pass_marks,
        })

    context = {
        'subjects': subjects,
        'subject_rows': subject_rows,
        'classes': classes,
        'group_choices': SUBJECT_GROUP_CHOICES,
        'class_filter': class_filter,
        'group_filter': group_filter,
        'search_query': search_query,
        'form': form,
        'is_admin_user': is_admin_user,
    }
    return render(request, 'academics/subject_list.html', context)


@login_required
@admin_required
def subject_edit(request, subject_id):
    school = getattr(request, 'school', None)
    sub = get_object_or_404(Subject.objects.filter(get_tenant_school_filter(school)), id=subject_id)

    if request.method == 'POST':
        form = SubjectForm(request.POST, instance=sub, school=school)
        if form.is_valid():
            updated_sub = form.save(commit=False)
            if school and not updated_sub.school_id:
                updated_sub.school = school
            updated_sub.save()
            form.save_m2m()

            if request.POST.get('sync_exam_subjects') in ('1', 'on', 'true'):
                from examinations.models import ExamSubject
                ExamSubject.objects.filter(subject=updated_sub).update(
                    has_cq=updated_sub.has_cq,
                    cq_full_marks=updated_sub.cq_full_marks,
                    cq_pass_marks=updated_sub.cq_pass_marks,
                    has_mcq=updated_sub.has_mcq,
                    mcq_full_marks=updated_sub.mcq_full_marks,
                    mcq_pass_marks=updated_sub.mcq_pass_marks,
                    has_practical=updated_sub.has_practical,
                    practical_full_marks=updated_sub.practical_full_marks,
                    practical_pass_marks=updated_sub.practical_pass_marks,
                    full_marks=updated_sub.full_marks,
                    pass_marks=updated_sub.pass_marks,
                )

            messages.success(request, f"Updated '{updated_sub.name} ({updated_sub.code})' successfully!")
        else:
            err_msg = '; '.join([f"{k}: {', '.join(v)}" for k, v in form.errors.items()])
            messages.error(request, f"Could not update subject '{sub.name}': {err_msg}")
    return redirect('subject_list')


@login_required
@admin_required
def subject_delete(request, subject_id):
    school = getattr(request, 'school', None)
    sub = get_object_or_404(Subject.objects.filter(get_tenant_school_filter(school)), id=subject_id)
    if request.method == 'POST':
        name = f"{sub.name} ({sub.code})"
        sub.delete()
        messages.success(request, f"Deleted subject '{name}'.")
    return redirect('subject_list')


@login_required
@admin_required
def subject_assignment_list(request):
    school = getattr(request, 'school', None)
    classes = ClassLevel.objects.filter(get_tenant_school_filter(school))
    assignments = ClassSubject.objects.filter(class_level__in=classes).select_related('class_level', 'section', 'subject', 'teacher').order_by('class_level__numeric_order', 'subject__name')
    form = ClassSubjectForm(school=school)

    if request.method == 'POST':
        form = ClassSubjectForm(request.POST, school=school)
        if form.is_valid():
            cs = form.save()
            teacher_name = cs.teacher.get_full_name() or cs.teacher.username if cs.teacher else "Unassigned"
            messages.success(request, f"Assigned '{cs.subject.name}' ({cs.class_level.name}) to {teacher_name}!")
            return redirect('subject_assignment_list')

    context = {
        'assignments': assignments,
        'form': form,
        'class_sections_json': json.dumps(get_class_sections_map(school)),
    }
    return render(request, 'academics/assignment_list.html', context)


@login_required
@admin_required
def delete_assignment(request, assignment_id):
    school = getattr(request, 'school', None)
    classes = ClassLevel.objects.filter(get_tenant_school_filter(school))
    assignment = get_object_or_404(ClassSubject, id=assignment_id, class_level__in=classes)
    name = f"{assignment.class_level.name} - {assignment.subject.name}"
    assignment.delete()
    messages.success(request, f"Assignment for '{name}' was removed.")
    return redirect('subject_assignment_list')


@login_required
@admin_required
def student_promotion(request):
    school = getattr(request, 'school', None)
    has_filter_submission = any(k for k in request.GET.keys() if k not in ('tab', 'public', 'school_view'))
    form = PromotionFilterForm(request.GET if has_filter_submission else None, school=school)
    student_rows = []
    to_sections = []
    from_sections = []
    from_session = None
    from_class = None
    from_section = None
    to_session = None
    to_class = None
    to_section = None
    to_class_has_groups = False

    if form.is_valid():
        from_session = form.cleaned_data['from_session']
        from_class = form.cleaned_data['from_class']
        from_section = form.cleaned_data.get('from_section')
        to_session = form.cleaned_data['to_session']
        to_class = form.cleaned_data['to_class']
        to_section = form.cleaned_data.get('to_section')
        failed_action = form.cleaned_data.get('failed_action') or 'RETAIN'

        to_sections = list(to_class.sections.all())
        from_sections = list(from_class.sections.all())
        default_target_section = to_section or (to_sections[0] if to_sections else None)

        enrollments = StudentEnrollment.objects.filter(
            session=from_session,
            class_level=from_class
        )
        if from_section:
            enrollments = enrollments.filter(section=from_section)

        enrollments = list(enrollments.select_related('student', 'class_level', 'section').order_by('section__name', 'roll_number'))

        from examinations.models import Exam, StudentMark
        from examinations.views import compute_promotion_evaluation, calculate_student_exam_result

        # Evaluate Academic Performance & Merit Ranking from source session
        exams = list(Exam.objects.filter(session=from_session).order_by('start_date', 'id'))
        eval_map = {}
        if len(exams) >= 2:
            try:
                eval_records = compute_promotion_evaluation(exams[0], exams[1], from_class, section=from_section)
                eval_map = {r['student'].id: r for r in eval_records}
            except Exception:
                eval_map = {}
        elif len(exams) == 1:
            try:
                single_exam = exams[0]
                for enr in enrollments:
                    marks = list(StudentMark.objects.filter(student=enr.student, exam_subject__exam=single_exam))
                    res = calculate_student_exam_result(enr.student, marks, from_class)
                    is_passed = bool(res.get('all_passed', res.get('is_passed', False)))
                    failed_count = len(res.get('failed_subjects', [])) if not is_passed else 0
                    gpa = float(res.get('gpa') or 0.0) if res.get('gpa') is not None else 0.0
                    total_obt = float(res.get('total_obtained') or 0.0)
                    total_full = float(res.get('total_full_marks') or 100.0)
                    pct = round((total_obt / total_full * 100), 1) if total_full > 0 else 0.0
                    b1_marks = float(res.get('bangla_1st_marks', 0.0))
                    eval_map[enr.student.id] = {
                        'student': enr.student,
                        'enrollment': enr,
                        'status': 'PROMOTED' if is_passed else 'RETAINED',
                        'cumulative_gpa': gpa,
                        'gpa': gpa,
                        'cumulative_total': total_obt,
                        'total_obtained': total_obt,
                        'cumulative_percentage': pct,
                        'percentage': pct,
                        'final_grade': res.get('overall_grade', 'F' if not is_passed else 'D'),
                        'failed_count': failed_count,
                        'bangla_1st_marks': b1_marks,
                    }
            except Exception:
                eval_map = {}

        if not eval_map and enrollments:
            # Fallback to direct StudentMarks in from_session
            from examinations.models import extract_bangla_1st_marks
            for enr in enrollments:
                marks = list(StudentMark.objects.filter(student=enr.student, exam_subject__exam__session=from_session))
                if marks:
                    total_obt = sum(float(m.marks_obtained) for m in marks if not m.is_absent)
                    total_full = sum(float(m.exam_subject.full_marks) for m in marks)
                    pct = round((total_obt / total_full * 100), 1) if total_full > 0 else 0.0
                    has_failed = any(not m.is_passed for m in marks)
                    eval_map[enr.student.id] = {
                        'student': enr.student,
                        'enrollment': enr,
                        'status': 'RETAINED' if has_failed else 'PROMOTED',
                        'cumulative_gpa': 0.0,
                        'gpa': 0.0,
                        'cumulative_total': total_obt,
                        'total_obtained': total_obt,
                        'cumulative_percentage': pct,
                        'percentage': pct,
                        'final_grade': 'F' if has_failed else 'Pass',
                        'failed_count': sum(1 for m in marks if not m.is_passed),
                        'bangla_1st_marks': extract_bangla_1st_marks(marks),
                    }

        # Sort enrollments in Academic Merit Order:
        # Passing students: Highest GPA -> Total marks -> Bangla 1st paper marks -> Previous roll
        # Failing students: Less failing subjects -> Total marks -> Bangla 1st paper marks -> Previous roll
        def student_merit_key(enr):
            ev = eval_map.get(enr.student.id)
            if not ev:
                return (1, 999, 0, 0, enr.roll_number)
            is_promoted = (ev.get('status') == 'PROMOTED')
            gpa = float(ev.get('cumulative_gpa', ev.get('gpa', 0.0)) or 0.0)
            total = float(ev.get('cumulative_total', ev.get('total_obtained', 0.0)) or 0.0)
            b1 = float(ev.get('bangla_1st_marks', 0.0))
            fc = int(ev.get('failed_count', 0))
            if is_promoted:
                return (0, -gpa, -total, -b1, enr.roll_number)
            else:
                return (1, fc, -total, -b1, enr.roll_number)

        enrollments.sort(key=student_merit_key)

        # Build Merit Ranking maps: class-level rank (1..N) and section-level rank (1..M)
        merit_rank_map = {}
        section_rank_map = {}
        sec_counters = {}
        for rank, enr in enumerate(enrollments, start=1):
            merit_rank_map[enr.student.id] = rank
            sec_id = enr.section_id
            sec_counters[sec_id] = sec_counters.get(sec_id, 0) + 1
            section_rank_map[enr.student.id] = sec_counters[sec_id]

        existing_targets = {
            e.student_id: e for e in StudentEnrollment.objects.filter(
                session=to_session,
                student__in=[e.student for e in enrollments]
            ).select_related('class_level', 'section', 'fourth_subject')
        }

        from students.utils import (
            get_fourth_subjects_payload,
            is_senior_group_class,
            resolve_fourth_subject,
        )
        to_class_has_groups = is_senior_group_class(to_class)
        from_class_has_groups = is_senior_group_class(from_class)

        def _infer_group_from_section(sec_obj):
            if not sec_obj or not getattr(sec_obj, 'name', None):
                return None
            sn = sec_obj.name.lower()
            if 'science' in sn:
                return 'Science'
            if 'humanities' in sn or 'arts' in sn:
                return 'Humanities'
            if 'business' in sn or 'commerce' in sn:
                return 'Business Studies'
            return None

        # Handle POST: Execute the promotion
        if request.method == 'POST':
            promoted_count = 0
            retained_count = 0
            graduated_count = 0
            excluded_count = 0

            with transaction.atomic():
                for enr in enrollments:
                    st_id = enr.student.id
                    selected_action = request.POST.get(f'action_{st_id}', 'PROMOTE')
                    target_sec_id = request.POST.get(f'section_{st_id}')
                    roll_str = request.POST.get(f'roll_{st_id}', '').strip()
                    posted_group = (request.POST.get(f'group_{st_id}') or '').strip() or None
                    posted_fourth = (request.POST.get(f'fourth_subject_{st_id}') or '').strip() or None

                    fallback_roll = merit_rank_map.get(st_id, enr.roll_number)
                    try:
                        roll_num = int(roll_str) if roll_str and roll_str.isdigit() else fallback_roll
                    except ValueError:
                        roll_num = fallback_roll

                    target_sec = None
                    if target_sec_id and target_sec_id.isdigit():
                        target_sec = Section.objects.filter(id=int(target_sec_id)).first()

                    if not target_sec:
                        target_sec = default_target_section or enr.section

                    if selected_action == 'PROMOTE':
                        tgt_group = None
                        tgt_fourth = None
                        if to_class_has_groups:
                            tgt_group = posted_group or _infer_group_from_section(target_sec) or enr.group or None
                            raw_4th = posted_fourth
                            if not raw_4th and enr.fourth_subject and (not tgt_group or tgt_group == enr.group):
                                raw_4th = enr.fourth_subject
                            tgt_fourth, fourth_err = resolve_fourth_subject(
                                school=school, class_level=to_class, group=tgt_group, raw_value=raw_4th
                            )
                            if fourth_err:
                                tgt_fourth, _ = resolve_fourth_subject(
                                    school=school, class_level=to_class, group=tgt_group, raw_value=None
                                )

                        StudentEnrollment.objects.update_or_create(
                            student=enr.student,
                            session=to_session,
                            defaults={
                                'class_level': to_class,
                                'section': target_sec,
                                'roll_number': roll_num,
                                'group': tgt_group,
                                'fourth_subject': tgt_fourth,
                            }
                        )
                        promoted_count += 1
                    elif selected_action == 'RETAIN':
                        retain_sec = target_sec if target_sec and target_sec.class_level == from_class else enr.section
                        ret_group = None
                        ret_fourth = None
                        if from_class_has_groups:
                            ret_group = enr.group or _infer_group_from_section(retain_sec) or None
                            ret_fourth = enr.fourth_subject
                            if not ret_fourth and ret_group:
                                ret_fourth, _ = resolve_fourth_subject(
                                    school=school, class_level=from_class, group=ret_group, raw_value=None
                                )

                        StudentEnrollment.objects.update_or_create(
                            student=enr.student,
                            session=to_session,
                            defaults={
                                'class_level': from_class,
                                'section': retain_sec,
                                'roll_number': roll_num,
                                'group': ret_group,
                                'fourth_subject': ret_fourth,
                            }
                        )
                        retained_count += 1
                    elif selected_action == 'GRADUATE':
                        enr.student.is_active = False
                        enr.student.save()
                        graduated_count += 1
                    elif selected_action == 'EXCLUDE':
                        excluded_count += 1

                make_target_current = request.POST.get('make_target_current') == 'on'
                if make_target_current:
                    to_session.is_current = True
                    to_session.save()

            msg = (
                f"Academic Transition Executed: {promoted_count} students promoted to {to_class.name}, "
                f"{retained_count} retained in {from_class.name}, {graduated_count} marked graduated."
            )
            if excluded_count > 0:
                msg += f" ({excluded_count} students excluded)."
            if make_target_current:
                msg += f" (Session {to_session.name} is now the active current session)."
            messages.success(request, msg)
            existing_targets = {
                e.student_id: e for e in StudentEnrollment.objects.filter(
                    session=to_session,
                    student__in=[e.student for e in enrollments]
                ).select_related('class_level', 'section')
            }

        # Build table display rows
        for enr in enrollments:
            ev = eval_map.get(enr.student.id, {})
            target_enr = existing_targets.get(enr.student.id)

            status = ev.get('status')
            gpa = ev.get('cumulative_gpa', ev.get('gpa'))
            pct = ev.get('cumulative_percentage', ev.get('percentage'))
            final_grade = ev.get('final_grade', ev.get('overall_grade'))
            failed_count = ev.get('failed_count', 0)
            has_failed = failed_count > 0 or status == 'RETAINED'
            is_student_failed = has_failed or status == 'RETAINED'

            default_action = 'PROMOTE'
            if target_enr:
                if target_enr.class_level == from_class:
                    default_action = 'RETAIN'
                else:
                    default_action = 'PROMOTE'
            elif is_student_failed:
                # Apply administrator's failed students promotion policy
                default_action = failed_action
            else:
                default_action = 'PROMOTE'

            class_rank = merit_rank_map.get(enr.student.id, enr.roll_number)
            sec_rank = section_rank_map.get(enr.student.id, class_rank)
            default_roll = target_enr.roll_number if target_enr else class_rank

            selected_sec_id = target_enr.section_id if target_enr else (default_target_section.id if default_target_section else None)
            selected_group = None
            selected_fourth_id = None
            if to_class_has_groups:
                selected_group = (
                    (target_enr.group if target_enr and target_enr.group else None)
                    or enr.group
                    or _infer_group_from_section(default_target_section)
                    or ''
                )
                if target_enr and target_enr.fourth_subject_id:
                    selected_fourth_id = target_enr.fourth_subject_id
                elif enr.fourth_subject_id and (not selected_group or enr.group == selected_group):
                    selected_fourth_id = enr.fourth_subject_id
                elif selected_group:
                    def_4th, _ = resolve_fourth_subject(
                        school=school, class_level=to_class, group=selected_group, raw_value=None
                    )
                    if def_4th:
                        selected_fourth_id = def_4th.id

            student_rows.append({
                'enrollment': enr,
                'student': enr.student,
                'existing_target': target_enr,
                'overall_pct': pct,
                'gpa': gpa,
                'final_grade': final_grade,
                'failed_count': failed_count,
                'status': status,
                'has_failed': has_failed,
                'is_failed': is_student_failed,
                'default_action': default_action,
                'merit_rank': class_rank,
                'class_merit_rank': class_rank,
                'section_merit_rank': sec_rank,
                'default_roll': default_roll,
                'selected_section_id': selected_sec_id,
                'selected_group': selected_group,
                'selected_fourth_subject_id': selected_fourth_id,
            })

        passed_count = sum(1 for r in student_rows if not r['is_failed'])
        failed_count = sum(1 for r in student_rows if r['is_failed'])
    else:
        passed_count = 0
        failed_count = 0
        failed_action = 'RETAIN'

    context = {
        'form': form,
        'student_rows': student_rows,
        'passed_count': passed_count,
        'failed_count': failed_count,
        'failed_action': failed_action,
        'from_session': from_session,
        'from_class': from_class,
        'from_section': from_section,
        'to_session': to_session,
        'to_class': to_class,
        'to_section': to_section,
        'to_sections': to_sections,
        'from_sections': from_sections,
        'class_sections_json': json.dumps(get_class_sections_map(school)),
        'to_class_has_groups': to_class_has_groups if to_class else False,
        'group_choices': StudentEnrollment.GROUP_CHOICES,
        'fourth_subjects_json': json.dumps(get_fourth_subjects_payload(school)) if to_class else '{}',
    }
    return render(request, 'academics/promotion.html', context)


@login_required
@teacher_required
def timetable_view(request):
    """
    Renders the weekly class timetable grid and enables adding/modifying time periods and slot assignments.
    """
    school = getattr(request, 'school', None)
    has_filter_submission = any(k for k in request.GET.keys() if k not in ('tab', 'public', 'school_view'))
    filter_form = TimetableFilterForm(request.GET if has_filter_submission else None, school=school)
    period_form = ClassPeriodForm()
    entry_form = TimetableEntryForm(school=school)

    periods = ClassPeriod.objects.filter(get_tenant_school_filter(school)).order_by('period_number', 'start_time')
    days = [
        (1, 'Monday'),
        (2, 'Tuesday'),
        (3, 'Wednesday'),
        (4, 'Thursday'),
        (5, 'Friday'),
    ]

    selected_session = None
    selected_class = None
    selected_section = None
    matrix = []

    # Handle POST actions (Add Period, Delete Period, or Add Timetable Entry)
    if request.method == 'POST':
        action = request.POST.get('action')
        is_ajax = request.headers.get('x-requested-with') == 'XMLHttpRequest' or request.POST.get('ajax') == '1'

        if action == 'add_period':
            period_form = ClassPeriodForm(request.POST)
            if period_form.is_valid():
                p = period_form.save(commit=False)
                if school and not p.school_id:
                    p.school = school
                p.save()
                next_pnum = p.period_number + 1
                suggested_start = p.end_time.strftime('%H:%M') if p.end_time else ''
                next_name = f"Period {next_pnum}" if (p.name and p.name.startswith("Period ")) else ""

                if is_ajax:
                    return JsonResponse({
                        'success': True,
                        'message': f"Period '{p.name}' ({p.start_time.strftime('%H:%M')} - {p.end_time.strftime('%H:%M')}) added successfully!",
                        'period': {
                            'id': p.id,
                            'name': p.name,
                            'period_number': p.period_number,
                            'start_time': p.start_time.strftime('%H:%M'),
                            'end_time': p.end_time.strftime('%H:%M'),
                            'is_break': p.is_break,
                            'type_display': 'Break / Recess' if p.is_break else 'Class Period',
                        },
                        'next_period_number': next_pnum,
                        'suggested_start_time': suggested_start,
                        'suggested_name': next_name,
                    })

                messages.success(request, f"Period '{p.name}' ({p.start_time.strftime('%H:%M')} - {p.end_time.strftime('%H:%M')}) added successfully!")
                return redirect(request.get_full_path())
            else:
                if is_ajax:
                    errors = {f: [str(e) for e in errs] for f, errs in period_form.errors.items()}
                    return JsonResponse({'success': False, 'errors': errors}, status=400)
                messages.error(request, "Failed to create time period. Please check form inputs.")

        elif action == 'edit_period':
            period_id = request.POST.get('period_id')
            p = ClassPeriod.objects.filter(get_tenant_school_filter(school), id=period_id).first()
            if not p:
                if is_ajax:
                    return JsonResponse({'success': False, 'error': 'Period not found.'}, status=404)
                messages.error(request, "Period not found.")
                return redirect(request.get_full_path())

            period_form = ClassPeriodForm(request.POST, instance=p)
            if period_form.is_valid():
                p = period_form.save()
                if is_ajax:
                    return JsonResponse({
                        'success': True,
                        'message': f"Period '{p.name}' updated successfully!",
                        'period': {
                            'id': p.id,
                            'name': p.name,
                            'period_number': p.period_number,
                            'start_time': p.start_time.strftime('%H:%M'),
                            'end_time': p.end_time.strftime('%H:%M'),
                            'is_break': p.is_break,
                            'type_display': 'Break / Recess' if p.is_break else 'Class Period',
                        }
                    })
                messages.success(request, f"Period '{p.name}' updated successfully!")
                return redirect(request.get_full_path())
            else:
                if is_ajax:
                    errors = {f: [str(e) for e in errs] for f, errs in period_form.errors.items()}
                    return JsonResponse({'success': False, 'errors': errors}, status=400)
                messages.error(request, "Failed to update time period. Please check form inputs.")

        elif action == 'delete_period':
            period_id = request.POST.get('period_id')
            p = ClassPeriod.objects.filter(get_tenant_school_filter(school), id=period_id).first()
            if p:
                p_name = p.name
                p.delete()
                if is_ajax:
                    return JsonResponse({
                        'success': True,
                        'message': f"Period '{p_name}' deleted successfully!",
                        'deleted_id': int(period_id)
                    })
                messages.success(request, f"Period '{p_name}' deleted successfully!")
                return redirect(request.get_full_path())
            else:
                if is_ajax:
                    return JsonResponse({'success': False, 'error': 'Period not found'}, status=404)
                messages.error(request, "Period not found.")

        elif action == 'add_entry':
            entry_form = TimetableEntryForm(request.POST, school=school)
            if entry_form.is_valid():
                try:
                    entry = entry_form.save()
                    teacher_str = f" with {entry.teacher.get_full_name() or entry.teacher.username}" if entry.teacher else ""
                    messages.success(request, f"Scheduled '{entry.subject.name}'{teacher_str} on {entry.get_day_of_week_display()} during {entry.period.name}!")
                    return redirect(f"{request.path}?session={entry.session_id}&class_level={entry.class_level_id}&section={entry.section_id}")
                except Exception as ex:
                    messages.error(request, str(ex))
            else:
                for field, err_list in entry_form.errors.items():
                    for err in err_list:
                        messages.error(request, f"{field.replace('_', ' ').title()}: {err}")

    # Build Matrix if filter form is valid
    if filter_form.is_valid():
        selected_session = filter_form.cleaned_data['session']
        selected_class = filter_form.cleaned_data['class_level']
        selected_section = filter_form.cleaned_data['section']

        # Prepopulate entry_form with selected values for easy modal entry
        entry_form = TimetableEntryForm(initial={
            'session': selected_session,
            'class_level': selected_class,
            'section': selected_section
        }, school=school)

        entries = TimetableEntry.objects.filter(
            session=selected_session,
            class_level=selected_class,
            section=selected_section
        ).select_related('period', 'subject', 'teacher')

        entry_map = {(e.day_of_week, e.period_id): e for e in entries}

        for day_code, day_name in days:
            row_slots = []
            for p in periods:
                row_slots.append({
                    'period': p,
                    'entry': entry_map.get((day_code, p.id)),
                })
            matrix.append({
                'day_code': day_code,
                'day_name': day_name,
                'slots': row_slots,
            })

    context = {
        'filter_form': filter_form,
        'period_form': period_form,
        'entry_form': entry_form,
        'periods': periods,
        'days': days,
        'matrix': matrix,
        'selected_session': selected_session,
        'selected_class': selected_class,
        'selected_section': selected_section,
        'class_sections_json': json.dumps(get_class_sections_map(school)),
    }
    return render(request, 'academics/timetable.html', context)


@login_required
@admin_required
def delete_timetable_entry(request, entry_id):
    school = getattr(request, 'school', None)
    classes = ClassLevel.objects.filter(get_tenant_school_filter(school))
    entry = get_object_or_404(TimetableEntry, id=entry_id, class_level__in=classes)
    redir_url = f"{reverse('timetable_view')}?session={entry.session_id}&class_level={entry.class_level_id}&section={entry.section_id}"
    entry_desc = f"{entry.subject.name} on {entry.get_day_of_week_display()} ({entry.period.name})"
    entry.delete()
    messages.success(request, f"Scheduled slot '{entry_desc}' was removed.")
    return redirect(redir_url)


@login_required
@teacher_required
def teacher_timetable(request):
    """
    Personalized timetable view for teachers showing their assigned teaching schedule across all classes.
    """
    school = getattr(request, 'school', None)
    days = [
        (1, 'Monday'),
        (2, 'Tuesday'),
        (3, 'Wednesday'),
        (4, 'Thursday'),
        (5, 'Friday'),
    ]
    periods = ClassPeriod.objects.filter(get_tenant_school_filter(school)).order_by('period_number', 'start_time')

    entries = TimetableEntry.objects.filter(
        get_tenant_school_filter(school, prefix='class_level__'),
        teacher=request.user
    ).select_related('session', 'class_level', 'section', 'period', 'subject')

    entry_map = {(e.day_of_week, e.period_id): e for e in entries}

    matrix = []
    for day_code, day_name in days:
        row_slots = []
        for p in periods:
            row_slots.append({
                'period': p,
                'entry': entry_map.get((day_code, p.id)),
            })
        matrix.append({
            'day_code': day_code,
            'day_name': day_name,
            'slots': row_slots,
        })

    context = {
        'days': days,
        'periods': periods,
        'matrix': matrix,
        'total_assigned_classes': entries.count(),
    }
    return render(request, 'academics/teacher_timetable.html', context)
