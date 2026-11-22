import csv
import json
from decimal import Decimal
from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.db import transaction
from django.http import HttpResponse, JsonResponse
from .models import (
    Exam, ExamSubject, StudentMark, GradeScale,
    is_junior_class, get_combined_subject_type,
    link_combined_marks, get_curriculum_subject_grade_points
)
from .forms import MarksFilterForm, TabulationFilterForm, ExamForm
from core.models import AcademicTerm
from .pdf_generator import generate_report_card_pdf
from students.models import StudentEnrollment, Student
from academics.models import ClassLevel, Section, Subject

@login_required
def exam_list(request):
    exams = Exam.objects.select_related('session', 'term').order_by('-start_date')
    return render(request, 'examinations/exam_list.html', {'exams': exams})


@login_required
def toggle_publish_exam(request, exam_id):
    exam = get_object_or_404(Exam, id=exam_id)
    exam.is_published = not exam.is_published
    exam.save()
    status_str = "Published" if exam.is_published else "Unpublished (Draft)"
    messages.success(request, f"Exam '{exam.name}' is now {status_str}.")
    return redirect('exam_list')


@login_required
def exam_create(request):
    if request.method == 'POST':
        form = ExamForm(request.POST)
        if form.is_valid():
            exam = form.save()
            messages.success(request, f"Examination '{exam.name}' created successfully!")
            return redirect('exam_list')
    else:
        form = ExamForm()

    terms_data = [
        {'id': t.id, 'name': t.name, 'session_id': t.session_id}
        for t in AcademicTerm.objects.all().order_by('name')
    ]
    return render(request, 'examinations/exam_form.html', {
        'form': form,
        'title': 'Create New Examination',
        'is_edit': False,
        'terms_json': json.dumps(terms_data),
    })


@login_required
def exam_edit(request, exam_id):
    exam = get_object_or_404(Exam, id=exam_id)
    if request.method == 'POST':
        form = ExamForm(request.POST, instance=exam)
        if form.is_valid():
            exam = form.save()
            messages.success(request, f"Examination '{exam.name}' updated successfully!")
            return redirect('exam_list')
    else:
        form = ExamForm(instance=exam)

    terms_data = [
        {'id': t.id, 'name': t.name, 'session_id': t.session_id}
        for t in AcademicTerm.objects.all().order_by('name')
    ]
    return render(request, 'examinations/exam_form.html', {
        'form': form,
        'exam': exam,
        'title': f'Edit Examination: {exam.name}',
        'is_edit': True,
        'terms_json': json.dumps(terms_data),
    })


@login_required
def exam_delete(request, exam_id):
    exam = get_object_or_404(Exam, id=exam_id)
    if request.method == 'POST':
        exam_name = exam.name
        exam.delete()
        messages.success(request, f"Examination '{exam_name}' has been deleted successfully.")
    return redirect('exam_list')


@login_required
def marks_entry(request):
    """
    Quick Mark Entry View:
    Allows high-speed mark input across CQ, MCQ, and Practical components
    with Enter key navigation, separate component pass validation, and live calculations.
    """
    has_filter_submission = ('class_level' in request.GET and 'subject' in request.GET) or request.method == 'POST'

    if has_filter_submission:
        form = MarksFilterForm(request.GET or None)
    else:
        initial_data = {}
        exam_id = request.GET.get('exam')
        if exam_id:
            exam_obj = Exam.objects.filter(id=exam_id).select_related('session').first()
            if exam_obj:
                initial_data['exam'] = exam_obj
                initial_data['session'] = exam_obj.session
        class_id = request.GET.get('class_level')
        if class_id:
            initial_data['class_level'] = class_id
        group = request.GET.get('group')
        if group:
            initial_data['group'] = group
        form = MarksFilterForm(initial=initial_data)

    student_rows = []
    exam_subject = None
    students_dict = {}

    if form.is_valid():
        session = form.cleaned_data['session']
        exam = form.cleaned_data['exam']
        class_level = form.cleaned_data['class_level']
        section = form.cleaned_data.get('section')
        subject = form.cleaned_data['subject']

        # Get or create the ExamSubject configuration with full component breakdown
        exam_subject, _ = ExamSubject.objects.get_or_create(
            exam=exam,
            class_level=class_level,
            subject=subject,
            defaults={
                'has_cq': subject.has_cq,
                'cq_full_marks': subject.cq_full_marks,
                'cq_pass_marks': subject.cq_pass_marks,
                'has_mcq': subject.has_mcq,
                'mcq_full_marks': subject.mcq_full_marks,
                'mcq_pass_marks': subject.mcq_pass_marks,
                'has_practical': subject.has_practical,
                'practical_full_marks': subject.practical_full_marks,
                'practical_pass_marks': subject.practical_pass_marks,
                'full_marks': subject.full_marks,
                'pass_marks': subject.pass_marks,
            }
        )

        is_ajax = request.headers.get('x-requested-with') == 'XMLHttpRequest' or request.POST.get('ajax') == '1'

        # Handle POST actions (Single AJAX Save or Bulk Save)
        if request.method == 'POST':
            action = request.POST.get('action')

            if action == 'save_single':
                student_id = request.POST.get('student_id')
                roll_number = request.POST.get('roll_number')

                student = None
                if student_id:
                    student = Student.objects.filter(id=student_id).first()
                elif roll_number:
                    enr = StudentEnrollment.objects.filter(
                        session=session, class_level=class_level, roll_number=roll_number
                    ).first()
                    if enr:
                        student = enr.student

                if not student:
                    return JsonResponse({
                        'success': False,
                        'error': f"Student with Roll #{roll_number or student_id} not found in this class/session."
                    }, status=404)

                is_absent = request.POST.get('is_absent') in ['true', '1', 'on']
                cq_raw = request.POST.get('cq_marks', '').strip()
                mcq_raw = request.POST.get('mcq_marks', '').strip()
                prac_raw = request.POST.get('practical_marks', '').strip()
                remarks = request.POST.get('remarks', '').strip()

                try:
                    cq = Decimal(str(cq_raw)) if cq_raw and not is_absent else Decimal('0.00')
                except Exception:
                    return JsonResponse({
                        'success': False,
                        'error': f"Invalid CQ marks value: '{cq_raw}'"
                    }, status=400)

                try:
                    mcq = Decimal(str(mcq_raw)) if mcq_raw and not is_absent else Decimal('0.00')
                except Exception:
                    return JsonResponse({
                        'success': False,
                        'error': f"Invalid MCQ marks value: '{mcq_raw}'"
                    }, status=400)

                try:
                    prac = Decimal(str(prac_raw)) if prac_raw and not is_absent else Decimal('0.00')
                except Exception:
                    return JsonResponse({
                        'success': False,
                        'error': f"Invalid Practical marks value: '{prac_raw}'"
                    }, status=400)

                # Constraints validation
                if exam_subject.has_cq:
                    if cq < Decimal('0.00'):
                        return JsonResponse({
                            'success': False,
                            'error': f"CQ marks cannot be negative ({cq:g})"
                        }, status=400)
                    if cq > exam_subject.cq_full_marks:
                        return JsonResponse({
                            'success': False,
                            'error': f"CQ marks ({cq:g}) exceeds full marks ({exam_subject.cq_full_marks:g})"
                        }, status=400)

                if exam_subject.has_mcq:
                    if mcq < Decimal('0.00'):
                        return JsonResponse({
                            'success': False,
                            'error': f"MCQ marks cannot be negative ({mcq:g})"
                        }, status=400)
                    if mcq > exam_subject.mcq_full_marks:
                        return JsonResponse({
                            'success': False,
                            'error': f"MCQ marks ({mcq:g}) exceeds full marks ({exam_subject.mcq_full_marks:g})"
                        }, status=400)

                if exam_subject.has_practical:
                    if prac < Decimal('0.00'):
                        return JsonResponse({
                            'success': False,
                            'error': f"Practical marks cannot be negative ({prac:g})"
                        }, status=400)
                    if prac > exam_subject.practical_full_marks:
                        return JsonResponse({
                            'success': False,
                            'error': f"Practical marks ({prac:g}) exceeds full marks ({exam_subject.practical_full_marks:g})"
                        }, status=400)

                mark, _ = StudentMark.objects.update_or_create(
                    exam_subject=exam_subject,
                    student=student,
                    defaults={
                        'cq_marks': cq,
                        'mcq_marks': mcq,
                        'practical_marks': prac,
                        'is_absent': is_absent,
                        'remarks': remarks,
                    }
                )

                # Determine next roll number
                curr_enr = StudentEnrollment.objects.filter(
                    session=session, class_level=class_level, student=student
                ).first()
                curr_roll = curr_enr.roll_number if curr_enr else None

                next_enr = StudentEnrollment.objects.filter(
                    session=session, class_level=class_level, roll_number__gt=curr_roll
                ).order_by('roll_number').first() if curr_roll is not None else None

                return JsonResponse({
                    'success': True,
                    'message': f"Saved marks for {student.full_name} (Roll #{curr_roll})",
                    'student_id': student.id,
                    'roll_number': curr_roll,
                    'student_name': student.full_name,
                    'cq_marks': float(mark.cq_marks or Decimal('0.00')),
                    'mcq_marks': float(mark.mcq_marks or Decimal('0.00')),
                    'practical_marks': float(mark.practical_marks or Decimal('0.00')),
                    'marks_obtained': float(mark.marks_obtained),
                    'is_passed': mark.is_passed,
                    'failure_reasons': mark.failure_reasons,
                    'grade': mark.get_grade(),
                    'grade_point': float(mark.get_grade_point()),
                    'is_absent': mark.is_absent,
                    'next_roll': next_enr.roll_number if next_enr else None,
                    'next_student_name': next_enr.student.full_name if next_enr else None,
                })

            else:
                # Bulk Save: iterate through all students submitted in form
                student_ids = set()
                for key in request.POST.keys():
                    if key.startswith('cq_') or key.startswith('mcq_') or key.startswith('practical_') or key.startswith('marks_') or key.startswith('absent_'):
                        parts = key.split('_')
                        if len(parts) > 1 and parts[1].isdigit():
                            student_ids.add(int(parts[1]))

                enrollments_map = {
                    enr.student_id: enr.roll_number
                    for enr in StudentEnrollment.objects.filter(
                        session=session, class_level=class_level, student_id__in=student_ids
                    )
                }

                validation_errors = []
                parsed_entries = []

                for sid in sorted(student_ids):
                    student = Student.objects.filter(id=sid).first()
                    if not student:
                        continue

                    is_absent = f"absent_{sid}" in request.POST
                    remarks = request.POST.get(f"remarks_{sid}", "").strip()
                    roll_no = enrollments_map.get(sid)
                    roll_str = f"Roll #{roll_no}" if roll_no is not None else student.full_name

                    cq_raw = request.POST.get(f"cq_{sid}", "").strip()
                    mcq_raw = request.POST.get(f"mcq_{sid}", "").strip()
                    prac_raw = request.POST.get(f"practical_{sid}", "").strip()

                    # Fallback for legacy marks_ field
                    is_legacy_total = (not cq_raw and not mcq_raw and not prac_raw and f"marks_{sid}" in request.POST)
                    if is_legacy_total:
                        cq_raw = request.POST.get(f"marks_{sid}", "").strip()

                    if is_absent:
                        cq = Decimal('0.00')
                        mcq = Decimal('0.00')
                        prac = Decimal('0.00')
                    else:
                        if is_legacy_total:
                            # Validate legacy single total mark against full_marks
                            mcq = Decimal('0.00')
                            prac = Decimal('0.00')
                            if cq_raw:
                                try:
                                    cq = Decimal(str(cq_raw))
                                    if cq < Decimal('0.00'):
                                        validation_errors.append(f"{roll_str}: Marks cannot be negative ({cq:g})")
                                    elif cq > exam_subject.full_marks:
                                        validation_errors.append(f"{roll_str}: Marks ({cq:g}) exceeds full marks ({exam_subject.full_marks:g})")
                                except Exception:
                                    validation_errors.append(f"{roll_str}: Invalid mark value '{cq_raw}'")
                                    cq = Decimal('0.00')
                            else:
                                cq = Decimal('0.00')
                        else:
                            # CQ validation
                            if cq_raw:
                                try:
                                    cq = Decimal(str(cq_raw))
                                    if cq < Decimal('0.00'):
                                        validation_errors.append(f"{roll_str}: CQ marks cannot be negative ({cq:g})")
                                    elif exam_subject.has_cq and cq > exam_subject.cq_full_marks:
                                        validation_errors.append(f"{roll_str}: CQ marks ({cq:g}) exceeds full marks ({exam_subject.cq_full_marks:g})")
                                except Exception:
                                    validation_errors.append(f"{roll_str}: Invalid CQ mark '{cq_raw}'")
                                    cq = Decimal('0.00')
                            else:
                                cq = Decimal('0.00')

                            # MCQ validation
                            if mcq_raw:
                                try:
                                    mcq = Decimal(str(mcq_raw))
                                    if mcq < Decimal('0.00'):
                                        validation_errors.append(f"{roll_str}: MCQ marks cannot be negative ({mcq:g})")
                                    elif exam_subject.has_mcq and mcq > exam_subject.mcq_full_marks:
                                        validation_errors.append(f"{roll_str}: MCQ marks ({mcq:g}) exceeds full marks ({exam_subject.mcq_full_marks:g})")
                                except Exception:
                                    validation_errors.append(f"{roll_str}: Invalid MCQ mark '{mcq_raw}'")
                                    mcq = Decimal('0.00')
                            else:
                                mcq = Decimal('0.00')

                            # Practical validation
                            if prac_raw:
                                try:
                                    prac = Decimal(str(prac_raw))
                                    if prac < Decimal('0.00'):
                                        validation_errors.append(f"{roll_str}: Practical marks cannot be negative ({prac:g})")
                                    elif exam_subject.has_practical and prac > exam_subject.practical_full_marks:
                                        validation_errors.append(f"{roll_str}: Practical marks ({prac:g}) exceeds full marks ({exam_subject.practical_full_marks:g})")
                                except Exception:
                                    validation_errors.append(f"{roll_str}: Invalid Practical mark '{prac_raw}'")
                                    prac = Decimal('0.00')
                            else:
                                prac = Decimal('0.00')

                            if (cq + mcq + prac) > exam_subject.full_marks:
                                validation_errors.append(f"{roll_str}: Total marks ({cq + mcq + prac:g}) exceeds subject full marks ({exam_subject.full_marks:g})")

                    parsed_entries.append((student, cq, mcq, prac, is_absent, remarks))

                if validation_errors:
                    err_msg = "; ".join(validation_errors[:5])
                    if len(validation_errors) > 5:
                        err_msg += f" (and {len(validation_errors) - 5} more errors)"
                    if is_ajax:
                        return JsonResponse({'success': False, 'error': err_msg}, status=400)
                    messages.error(request, f"Cannot save marks due to invalid values: {err_msg}")
                    return redirect(request.get_full_path())

                with transaction.atomic():
                    for student, cq, mcq, prac, is_absent, remarks in parsed_entries:
                        StudentMark.objects.update_or_create(
                            exam_subject=exam_subject,
                            student=student,
                            defaults={
                                'cq_marks': cq,
                                'mcq_marks': mcq,
                                'practical_marks': prac,
                                'is_absent': is_absent,
                                'remarks': remarks,
                            }
                        )

                if is_ajax:
                    return JsonResponse({
                        'success': True,
                        'message': f"Marks successfully saved for all students in {subject.name}!"
                    })

                sec_str = f" - {section.name}" if section else ""
                messages.success(request, f"Marks successfully saved for {subject.name} ({class_level.name}{sec_str})!")
                return redirect(request.get_full_path())

        # Fetch enrolled students
        enrollment_filter = {
            'session': session,
            'class_level': class_level,
        }
        if section:
            enrollment_filter['section'] = section

        enrollments = StudentEnrollment.objects.filter(
            **enrollment_filter
        ).select_related('student', 'section').order_by('roll_number')

        # Existing marks dictionary for fast lookup: {student_id: StudentMark}
        existing_marks = {
            m.student_id: m for m in StudentMark.objects.filter(exam_subject=exam_subject)
        }

        for enr in enrollments:
            m = existing_marks.get(enr.student.id)
            has_entry = (m is not None)
            cq_val = m.cq_marks if has_entry and not m.is_absent else ''
            mcq_val = m.mcq_marks if has_entry and not m.is_absent else ''
            prac_val = m.practical_marks if has_entry and not m.is_absent else ''

            row_data = {
                'student': enr.student,
                'roll_number': enr.roll_number,
                'section_name': enr.section.name if enr.section else '-',
                'cq_marks': cq_val,
                'mcq_marks': mcq_val,
                'practical_marks': prac_val,
                'marks_obtained': m.marks_obtained if has_entry and not m.is_absent else '',
                'is_absent': m.is_absent if has_entry else False,
                'remarks': m.remarks if has_entry else '',
                'grade': m.get_grade() if has_entry else '-',
                'grade_point': m.get_grade_point() if has_entry else '-',
                'is_passed': m.is_passed if has_entry else None,
                'failure_reasons': m.failure_reasons if has_entry else [],
            }
            student_rows.append(row_data)

            # Build student JSON map for instant client-side lookup
            students_dict[str(enr.roll_number)] = {
                'id': enr.student.id,
                'name': enr.student.full_name,
                'roll': enr.roll_number,
                'section': enr.section.name if enr.section else '',
                'cq': float(m.cq_marks or 0.0) if has_entry and not m.is_absent else None,
                'mcq': float(m.mcq_marks or 0.0) if has_entry and not m.is_absent else None,
                'practical': float(m.practical_marks or 0.0) if has_entry and not m.is_absent else None,
                'is_absent': m.is_absent if has_entry else False,
            }

    def _get_subject_groups(subject_group, is_junior=False):
        if is_junior or not subject_group:
            return ['Science', 'Humanities', 'Business Studies', 'General']
        s_grp = str(subject_group).lower()
        if any(k in s_grp for k in ['general', 'islam', 'hindu', 'common', 'compulsory', 'religion']):
            return ['Science', 'Humanities', 'Business Studies', 'General']
        res = []
        if 'science' in s_grp:
            res.append('Science')
        if 'humanities' in s_grp:
            res.append('Humanities')
        if 'business' in s_grp:
            res.append('Business Studies')
        return res or ['General']

    # Build class -> offered subjects map for real-time frontend filtering
    class_subjects_map = {}
    classes_with_groups = []
    for cl in ClassLevel.objects.all().order_by('numeric_order'):
        if cl.has_groups:
            classes_with_groups.append(cl.id)
        subs = cl.offered_subjects.all().order_by('name')
        if not subs.exists():
            subs = Subject.objects.all().order_by('name')
        is_junior = not cl.has_groups
        class_subjects_map[str(cl.id)] = [
            {
                'id': s.id,
                'name': s.name,
                'code': s.code,
                'group': s.group or '',
                'groups': _get_subject_groups(s.group, is_junior=is_junior),
                'breakdown': s.breakdown_display,
                'label': f"{s.name} ({s.breakdown_display})"
            }
            for s in subs
        ]

    # Build class -> sections map
    class_sections_map = {}
    for sec in Section.objects.select_related('class_level').all().order_by('name'):
        class_sections_map.setdefault(str(sec.class_level_id), []).append({
            'id': sec.id,
            'name': sec.name,
        })

    # Build session -> exams map
    session_exams_map = {}
    for ex in Exam.objects.select_related('session').all().order_by('-start_date'):
        session_exams_map.setdefault(str(ex.session_id), []).append({
            'id': ex.id,
            'name': ex.name,
        })

    # Check junior and combined status for active subject
    is_junior = is_junior_class(exam_subject.class_level) if exam_subject else False
    is_combined = is_junior and (get_combined_subject_type(exam_subject.subject.code, exam_subject.subject.name) is not None) if exam_subject else False

    context = {
        'form': form,
        'student_rows': student_rows,
        'exam_subject': exam_subject,
        'is_junior_class': is_junior,
        'is_combined_subject': is_combined,
        'students_json': json.dumps(students_dict),
        'class_subjects_json': json.dumps(class_subjects_map),
        'classes_with_groups_json': json.dumps(classes_with_groups),
        'class_sections_json': json.dumps(class_sections_map),
        'session_exams_json': json.dumps(session_exams_map),
    }
    return render(request, 'examinations/marks_entry.html', context)


@login_required
def api_class_subjects(request):
    """API returning offered subjects and sections for a selected class level and optional group"""
    class_id = request.GET.get('class_level')
    group = request.GET.get('group', '').strip()
    if not class_id:
        return JsonResponse({'subjects': [], 'sections': [], 'has_groups': False})

    cl = ClassLevel.objects.filter(id=class_id).first()
    if not cl:
        return JsonResponse({'subjects': [], 'sections': [], 'has_groups': False})

    has_groups = cl.has_groups
    subs = cl.offered_subjects.all().order_by('name')
    if not subs.exists():
        subs = Subject.objects.all().order_by('name')

    def _get_subject_groups(subject_group, is_junior=False):
        if is_junior or not subject_group:
            return ['Science', 'Humanities', 'Business Studies', 'General']
        s_grp = str(subject_group).lower()
        if any(k in s_grp for k in ['general', 'islam', 'hindu', 'common', 'compulsory', 'religion']):
            return ['Science', 'Humanities', 'Business Studies', 'General']
        res = []
        if 'science' in s_grp:
            res.append('Science')
        if 'humanities' in s_grp:
            res.append('Humanities')
        if 'business' in s_grp:
            res.append('Business Studies')
        return res or ['General']

    subjects_data = []
    for s in subs:
        groups = _get_subject_groups(s.group, is_junior=(not has_groups))
        if group and has_groups:
            if group not in groups and 'General' not in groups:
                continue
        subjects_data.append({
            'id': s.id,
            'name': s.name,
            'code': s.code,
            'group': s.group or '',
            'groups': groups,
            'breakdown': s.breakdown_display,
            'label': f"{s.name} ({s.breakdown_display})"
        })

    sections_data = [
        {'id': sec.id, 'name': sec.name}
        for sec in Section.objects.filter(class_level=cl).order_by('name')
    ]

    return JsonResponse({
        'class_id': cl.id,
        'class_name': cl.name,
        'has_groups': has_groups,
        'group': group if has_groups else '',
        'subjects': subjects_data,
        'sections': sections_data
    })



@login_required
def report_card(request, student_id, exam_id):
    student = get_object_or_404(Student, id=student_id)
    exam = get_object_or_404(Exam, id=exam_id)

    enrollment = StudentEnrollment.objects.filter(
        student=student,
        session=exam.session
    ).select_related('class_level', 'section', 'session').first()

    marks = list(StudentMark.objects.filter(
        student=student,
        exam_subject__exam=exam
    ).select_related('exam_subject__subject', 'exam_subject__class_level').order_by('exam_subject__subject__name'))

    cl = enrollment.class_level if enrollment else (marks[0].exam_subject.class_level if marks else None)
    link_combined_marks(marks, cl)

    total_obtained = sum(m.marks_obtained for m in marks if not m.is_absent)
    total_full = sum(m.exam_subject.full_marks for m in marks)
    total_pass = sum(m.exam_subject.pass_marks for m in marks)

    overall_percentage = round((float(total_obtained) / float(total_full) * 100), 2) if total_full > 0 else 0.00
    all_passed = all(m.is_passed for m in marks) if marks else False

    grade_points = get_curriculum_subject_grade_points(marks, cl)
    gpa = round(sum(grade_points) / len(grade_points), 2) if grade_points else 0.00

    overall_scale = GradeScale.objects.filter(
        min_score__lte=overall_percentage,
        max_score__gte=overall_percentage
    ).first()

    grade_scales = GradeScale.objects.all().order_by('-min_score')

    context = {
        'student': student,
        'exam': exam,
        'enrollment': enrollment,
        'marks': marks,
        'total_obtained': total_obtained,
        'total_full': total_full,
        'total_pass': total_pass,
        'overall_percentage': overall_percentage,
        'all_passed': all_passed,
        'gpa': gpa,
        'overall_grade': overall_scale.grade_name if overall_scale else "N/A",
        'overall_remark': overall_scale.remark if overall_scale else "",
        'grade_scales': grade_scales,
    }
    return render(request, 'examinations/report_card.html', context)


@login_required
def report_card_pdf(request, student_id, exam_id):
    student = get_object_or_404(Student, id=student_id)
    exam = get_object_or_404(Exam, id=exam_id)

    # Permission check: students can only access their own published report cards
    if getattr(request.user, 'is_student', False):
        if not exam.is_published:
            messages.error(request, "This examination result has not been published yet.")
            return redirect('student_portal')
        if not (hasattr(request.user, 'student_profile') and request.user.student_profile == student):
            messages.error(request, "You do not have permission to access this report card.")
            return redirect('student_portal')

    pdf_bytes = generate_report_card_pdf(student, exam)
    safe_name = f"report_card_{student.admission_number}_{exam.name}".replace(' ', '_')
    response = HttpResponse(pdf_bytes, content_type='application/pdf')
    response['Content-Disposition'] = f'inline; filename="{safe_name}.pdf"'
    return response


@login_required
def tabulation_sheet(request):
    form = TabulationFilterForm(request.GET or None)
    student_rows = []
    exam_subjects = []
    stats = {}
    exam = None
    class_level = None
    section = None

    if form.is_valid():
        exam = form.cleaned_data['exam']
        class_level = form.cleaned_data['class_level']
        section = form.cleaned_data['section']

        exam_subjects = ExamSubject.objects.filter(
            exam=exam,
            class_level=class_level
        ).select_related('subject').order_by('subject__name')

        enrollments = StudentEnrollment.objects.filter(
            session=exam.session,
            class_level=class_level,
            section=section
        ).select_related('student').order_by('roll_number')

        marks = list(StudentMark.objects.filter(
            exam_subject__in=exam_subjects,
            student__in=[e.student for e in enrollments]
        ).select_related('exam_subject__subject', 'exam_subject__class_level', 'student'))

        link_combined_marks(marks, class_level)

        marks_map = {(m.student_id, m.exam_subject_id): m for m in marks}
        total_class_full = sum(es.full_marks for es in exam_subjects)

        passed_count = 0
        failed_count = 0
        all_gpas = []

        for enr in enrollments:
            student = enr.student
            sub_marks = []
            student_total = 0.0
            is_student_passed = True
            student_mark_objs = []

            for es in exam_subjects:
                mark_obj = marks_map.get((student.id, es.id))
                if mark_obj:
                    student_mark_objs.append(mark_obj)
                    if mark_obj.is_absent:
                        sub_marks.append({
                            'score': 'Abs',
                            'grade': 'Abs',
                            'gp': 0.0,
                            'passed': False,
                        })
                        is_student_passed = False
                    else:
                        student_total += float(mark_obj.marks_obtained)
                        grade = mark_obj.get_grade()
                        gp = float(mark_obj.get_grade_point())
                        passed = mark_obj.is_passed
                        if not passed:
                            is_student_passed = False
                        sub_marks.append({
                            'score': mark_obj.marks_obtained,
                            'grade': grade,
                            'gp': gp,
                            'passed': passed,
                        })
                else:
                    sub_marks.append({
                        'score': '-',
                        'grade': '-',
                        'gp': 0.0,
                        'passed': False,
                    })
                    is_student_passed = False

            student_gps = get_curriculum_subject_grade_points(student_mark_objs, class_level)
            pct = round((student_total / float(total_class_full) * 100), 2) if total_class_full > 0 else 0.0
            gpa = round(sum(student_gps) / len(student_gps), 2) if student_gps else 0.00

            overall_scale = GradeScale.objects.filter(min_score__lte=pct, max_score__gte=pct).first()
            overall_grade = overall_scale.grade_name if overall_scale else "N/A"

            if is_student_passed and exam_subjects.exists():
                passed_count += 1
            else:
                failed_count += 1

            all_gpas.append(gpa)

            student_rows.append({
                'enrollment': enr,
                'student': student,
                'sub_marks': sub_marks,
                'total_obtained': student_total,
                'percentage': pct,
                'gpa': gpa,
                'overall_grade': overall_grade,
                'is_passed': is_student_passed if exam_subjects.exists() else False,
            })

        total_students = len(enrollments)
        pass_rate = round((passed_count / total_students * 100), 1) if total_students > 0 else 0.0
        avg_gpa = round(sum(all_gpas) / len(all_gpas), 2) if all_gpas else 0.00

        stats = {
            'total_students': total_students,
            'passed_count': passed_count,
            'failed_count': failed_count,
            'pass_rate': pass_rate,
            'avg_gpa': avg_gpa,
            'total_full_marks': total_class_full,
        }

    context = {
        'form': form,
        'exam': exam,
        'class_level': class_level,
        'section': section,
        'exam_subjects': exam_subjects,
        'student_rows': student_rows,
        'stats': stats,
    }
    return render(request, 'examinations/tabulation_sheet.html', context)


@login_required
def export_tabulation_csv(request):
    exam_id = request.GET.get('exam')
    class_id = request.GET.get('class_level')
    section_id = request.GET.get('section')

    if not (exam_id and class_id and section_id):
        messages.error(request, "Please select an Exam, Class, and Section to export.")
        return redirect('tabulation_sheet')

    exam = get_object_or_404(Exam, id=exam_id)
    class_level = get_object_or_404(ClassLevel, id=class_id)
    section = get_object_or_404(Section, id=section_id)

    exam_subjects = ExamSubject.objects.filter(
        exam=exam, class_level=class_level
    ).select_related('subject').order_by('subject__name')

    enrollments = StudentEnrollment.objects.filter(
        session=exam.session, class_level=class_level, section=section
    ).select_related('student').order_by('roll_number')

    marks = list(StudentMark.objects.filter(
        exam_subject__in=exam_subjects,
        student__in=[e.student for e in enrollments]
    ).select_related('exam_subject__subject', 'exam_subject__class_level', 'student'))

    link_combined_marks(marks, class_level)

    marks_map = {(m.student_id, m.exam_subject_id): m for m in marks}
    total_class_full = sum(es.full_marks for es in exam_subjects)

    response = HttpResponse(content_type='text/csv')
    safe_name = f"tabulation_{class_level.name}_{section.name}_{exam.name}".replace(' ', '_')
    response['Content-Disposition'] = f'attachment; filename="{safe_name}.csv"'

    writer = csv.writer(response)
    header = ['Roll', 'Student Name', 'Admission No']
    for es in exam_subjects:
        header.append(f"{es.subject.name} ({int(es.full_marks)})")
    header.extend(['Total Obtained', 'Percentage', 'GPA', 'Overall Grade', 'Status'])
    writer.writerow(header)

    for enr in enrollments:
        st = enr.student
        row = [enr.roll_number, st.full_name, st.admission_number]
        student_total = 0.0
        student_mark_objs = []
        is_passed = True

        for es in exam_subjects:
            m = marks_map.get((st.id, es.id))
            if m:
                student_mark_objs.append(m)
                if m.is_absent:
                    row.append('Absent')
                    is_passed = False
                else:
                    student_total += float(m.marks_obtained)
                    row.append(f"{m.marks_obtained} ({m.get_grade()})")
                    if not m.is_passed:
                        is_passed = False
            else:
                row.append('-')
                is_passed = False

        student_gps = get_curriculum_subject_grade_points(student_mark_objs, class_level)
        pct = round((student_total / float(total_class_full) * 100), 2) if total_class_full > 0 else 0.0
        gpa = round(sum(student_gps) / len(student_gps), 2) if student_gps else 0.00
        overall_scale = GradeScale.objects.filter(min_score__lte=pct, max_score__gte=pct).first()
        grade_str = overall_scale.grade_name if overall_scale else "N/A"

        row.extend([
            student_total,
            f"{pct}%",
            gpa,
            grade_str,
            'PASSED' if (is_passed and exam_subjects.exists()) else 'FAILED'
        ])
        writer.writerow(row)

    return response


