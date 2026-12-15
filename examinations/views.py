import csv
import json
import math
from decimal import Decimal
from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.db import transaction
from django.http import HttpResponse, JsonResponse
from .models import (
    Exam, ExamSubject, StudentMark, GradeScale,
    is_junior_class, get_combined_subject_type,
    link_combined_marks, prepare_marksheet_marks, get_curriculum_subject_grade_points,
    calculate_student_exam_result,
    resolve_overall_grade_and_remark, get_subject_religion_type,
    is_student_applicable_for_subject, get_subject_order_priority,
    get_short_subject_name, get_tabulation_subject_short_name, build_tabulation_columns,
    ensure_exam_subjects_for_class, get_student_marksheet_marks,
    compute_merit_sort_key, passing_student_merit_key, failing_student_merit_key,
    extract_bangla_1st_marks
)
from .forms import MarksFilterForm, TabulationFilterForm, ExamForm, ResultSheetFilterForm
from .excel_marks import (
    parse_marks_spreadsheet, is_absent_token,
    build_marks_xlsx_bytes, build_marks_csv_bytes,
)
from core.models import AcademicTerm, AcademicSession, SchoolSetting, get_tenant_school_filter
from .pdf_generator import generate_report_card_pdf
from students.models import StudentEnrollment, Student
from academics.models import ClassLevel, Section, Subject, ClassSubject
from accounts.decorators import admin_required, teacher_required

@login_required
def exam_list(request):
    school = getattr(request, 'school', None)
    exams = Exam.objects.filter(get_tenant_school_filter(school)).select_related('session', 'term').order_by('-start_date')
    return render(request, 'examinations/exam_list.html', {'exams': exams})


@login_required
@admin_required
def toggle_publish_exam(request, exam_id):
    school = getattr(request, 'school', None)
    exam = get_object_or_404(Exam, get_tenant_school_filter(school), id=exam_id)
    exam.is_published = not exam.is_published
    exam.save()
    status_str = "Published" if exam.is_published else "Unpublished (Draft)"
    messages.success(request, f"Exam '{exam.name}' is now {status_str}.")
    return redirect('exam_list')


@login_required
@admin_required
def exam_create(request):
    school = getattr(request, 'school', None)
    if request.method == 'POST':
        form = ExamForm(request.POST, school=school)
        if form.is_valid():
            exam = form.save(commit=False)
            if school and not exam.school_id:
                exam.school = school
            exam.save()
            messages.success(request, f"Examination '{exam.name}' created successfully!")
            return redirect('exam_list')
    else:
        form = ExamForm(school=school)

    terms_data = [
        {'id': t.id, 'name': t.name, 'session_id': t.session_id}
        for t in AcademicTerm.objects.filter(get_tenant_school_filter(school, prefix='session__')).order_by('name')
    ]
    return render(request, 'examinations/exam_form.html', {
        'form': form,
        'title': 'Create New Examination',
        'is_edit': False,
        'terms_json': json.dumps(terms_data),
    })


@login_required
@admin_required
def exam_edit(request, exam_id):
    school = getattr(request, 'school', None)
    exam = get_object_or_404(Exam, get_tenant_school_filter(school), id=exam_id)
    if request.method == 'POST':
        form = ExamForm(request.POST, instance=exam, school=school)
        if form.is_valid():
            exam = form.save()
            messages.success(request, f"Examination '{exam.name}' updated successfully!")
            return redirect('exam_list')
    else:
        form = ExamForm(instance=exam, school=school)

    terms_data = [
        {'id': t.id, 'name': t.name, 'session_id': t.session_id}
        for t in AcademicTerm.objects.filter(get_tenant_school_filter(school, prefix='session__')).order_by('name')
    ]
    return render(request, 'examinations/exam_form.html', {
        'form': form,
        'exam': exam,
        'title': f'Edit Examination: {exam.name}',
        'is_edit': True,
        'terms_json': json.dumps(terms_data),
    })


@login_required
@admin_required
def exam_delete(request, exam_id):
    school = getattr(request, 'school', None)
    exam = get_object_or_404(Exam, get_tenant_school_filter(school), id=exam_id)
    if request.method == 'POST':
        exam_name = exam.name
        exam.delete()
        messages.success(request, f"Examination '{exam_name}' has been deleted successfully.")
    return redirect('exam_list')


def _normalize_roll_key(raw_val):
    s = str(raw_val or '').strip()
    if not s:
        return ''
    try:
        dec = Decimal(s)
        if dec == dec.to_integral_value():
            return str(int(dec))
    except Exception:
        pass
    return s


def _handle_marks_spreadsheet_upload(request, session, exam_subject, class_level, section, subject):
    """
    Validate and import marks from an uploaded .xlsx or .csv file into StudentMark rows.
    Follows the template rules: empty mark boxes leave existing marks untouched, and 'A' marks absent.
    """
    uploaded_file = request.FILES.get('marks_file')
    if not uploaded_file:
        return False, "Please choose an Excel (.xlsx) or CSV (.csv) file to upload."

    try:
        parsed = parse_marks_spreadsheet(uploaded_file)
    except ValueError as exc:
        return False, str(exc)

    banner_sub = (parsed.get('banner_subject') or '').strip()
    if banner_sub and banner_sub.lower() != subject.name.strip().lower():
        return False, (
            f"Subject mismatch: the uploaded file is for '{banner_sub}', "
            f"but '{subject.name}' is selected. Please select '{banner_sub}' first."
        )

    cq_label = 'WRITTEN' if (exam_subject.has_cq and not exam_subject.has_mcq and not exam_subject.has_practical) else 'CQ'
    comp_specs = [
        ('cq', cq_label, 'cq_marks', exam_subject.has_cq, exam_subject.cq_full_marks),
        ('mcq', 'MCQ', 'mcq_marks', exam_subject.has_mcq, exam_subject.mcq_full_marks),
        ('practical', 'PRACTICAL', 'practical_marks', exam_subject.has_practical, exam_subject.practical_full_marks),
    ]
    active_specs = [spec for spec in comp_specs if spec[3]]
    inactive_specs = [spec for spec in comp_specs if not spec[3]]
    cols = parsed['columns']

    # Allow simplified single-component sheets that only provide a 'Total'/'Marks' column
    use_total_as_single = (
        len(active_specs) == 1
        and 'total' in cols
        and not any(k in cols for k, _, _, _, _ in comp_specs)
    )
    if not use_total_as_single and not any(spec[0] in cols for spec in active_specs):
        expected = ', '.join(spec[1] for spec in active_specs)
        return False, f"No matching mark columns found. Expected column(s): {expected}."

    rows = parsed['rows']
    for key, label, _, _, _ in inactive_specs:
        if key in cols and any(r.get(f'{key}_raw') for r in rows):
            return False, (
                f"Column mismatch: uploaded file contains {label} marks, "
                f"but '{subject.name}' does not include a {label} component."
            )

    enrollment_filter = {
        'session': session,
        'class_level': class_level,
    }
    if section:
        enrollment_filter['section'] = section

    enrollments = list(
        StudentEnrollment.objects.filter(**enrollment_filter)
        .select_related('student', 'section', 'fourth_subject')
        .order_by('roll_number')
    )
    by_roll = {}
    for enr in enrollments:
        by_roll.setdefault(_normalize_roll_key(enr.roll_number), []).append(enr)

    existing_marks = {
        m.student_id: m for m in StudentMark.objects.filter(exam_subject=exam_subject)
    }

    validation_errors = []
    parsed_entries = []
    skipped_blank = 0

    for r in rows:
        row_num = r['row_num']
        roll_key = _normalize_roll_key(r['roll_raw'])
        if not roll_key:
            continue

        candidates = by_roll.get(roll_key, [])
        if len(candidates) > 1:
            if r['section']:
                sec_lower = r['section'].strip().lower()
                sec_matches = [c for c in candidates if c.section and c.section.name.strip().lower() == sec_lower]
                if sec_matches:
                    candidates = sec_matches
            if len(candidates) > 1 and r['name']:
                name_lower = r['name'].strip().lower()
                name_matches = [c for c in candidates if c.student.full_name.strip().lower() == name_lower]
                if name_matches:
                    candidates = name_matches
            if len(candidates) > 1 and r['group']:
                grp_lower = r['group'].strip().lower()
                grp_matches = [c for c in candidates if (c.group or '').strip().lower() == grp_lower]
                if grp_matches:
                    candidates = grp_matches

        if not candidates:
            validation_errors.append(f"Row {row_num}: Student with Roll #{r['roll_raw']} not found in this class/section.")
            continue
        if len(candidates) > 1:
            validation_errors.append(
                f"Row {row_num}: Roll #{r['roll_raw']} exists in multiple sections. Select a specific Section filter before uploading."
            )
            continue

        enr = candidates[0]
        student = enr.student
        roll_str = f"Roll #{enr.roll_number}"

        raw_by_comp = {}
        for comp_key, _, _, _, _ in active_specs:
            if use_total_as_single:
                raw_by_comp[comp_key] = r.get('total_raw', '')
            else:
                raw_by_comp[comp_key] = r.get(f'{comp_key}_raw', '')

        has_any_absent = is_absent_token(r.get('absent_raw')) or any(
            is_absent_token(v) for v in raw_by_comp.values()
        )
        non_absent_values = [
            v for v in raw_by_comp.values() if v and not is_absent_token(v)
        ]

        # Empty mark boxes change nothing
        if not has_any_absent and not non_absent_values:
            skipped_blank += 1
            continue

        if not is_student_applicable_for_subject(enr, subject, class_level=class_level):
            grp_str = f" ('{enr.group}')" if enr.group else ""
            extra_4th = (
                f" (4th subject: {enr.fourth_subject.name})"
                if (getattr(subject, 'is_optional', False) and enr.fourth_subject_id)
                else ""
            )
            validation_errors.append(
                f"Row {row_num} ({roll_str}): Subject '{subject.name}' is not in student's academic group{grp_str}{extra_4th}."
            )
            continue

        existing = existing_marks.get(student.id)

        if has_any_absent:
            if non_absent_values:
                validation_errors.append(
                    f"Row {row_num} ({roll_str}): Cannot combine 'A' (absent) with numeric marks."
                )
                continue
            parsed_entries.append((
                student,
                Decimal('0.00'),
                Decimal('0.00'),
                Decimal('0.00'),
                True,
                r.get('remarks') or (existing.remarks if existing else ''),
            ))
            continue

        comp_values = {'cq': Decimal('0.00'), 'mcq': Decimal('0.00'), 'practical': Decimal('0.00')}
        row_failed = False
        for comp_key, comp_label, model_field, _, max_val in active_specs:
            raw_val = raw_by_comp[comp_key]
            if not raw_val:
                if existing and not existing.is_absent:
                    comp_values[comp_key] = getattr(existing, model_field) or Decimal('0.00')
                else:
                    comp_values[comp_key] = Decimal('0.00')
                continue
            try:
                num = Decimal(str(raw_val))
            except Exception:
                validation_errors.append(f"Row {row_num} ({roll_str}): Invalid {comp_label} mark '{raw_val}'.")
                row_failed = True
                continue
            if num < Decimal('0.00'):
                validation_errors.append(f"Row {row_num} ({roll_str}): {comp_label} marks cannot be negative ({num:g}).")
                row_failed = True
            elif num > max_val:
                validation_errors.append(
                    f"Row {row_num} ({roll_str}): {comp_label} marks ({num:g}) exceeds full marks ({max_val:g})."
                )
                row_failed = True
            else:
                comp_values[comp_key] = num

        if row_failed:
            continue

        total_mark = comp_values['cq'] + comp_values['mcq'] + comp_values['practical']
        if total_mark > exam_subject.full_marks:
            validation_errors.append(
                f"Row {row_num} ({roll_str}): Total marks ({total_mark:g}) exceeds subject full marks ({exam_subject.full_marks:g})."
            )
            continue

        remarks_val = r.get('remarks') or (existing.remarks if existing else '')
        parsed_entries.append((
            student,
            comp_values['cq'],
            comp_values['mcq'],
            comp_values['practical'],
            False,
            remarks_val,
        ))

    if validation_errors:
        preview = '; '.join(validation_errors[:5])
        more = f" (+{len(validation_errors) - 5} more error(s))" if len(validation_errors) > 5 else ""
        return False, f"Excel/CSV import aborted — please fix: {preview}{more}"

    if not parsed_entries:
        return True, f"No marks updated: all {skipped_blank} row(s) had empty mark boxes (unchanged)."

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

    sec_str = f" - {section.name}" if section else ""
    return True, (
        f"Imported marks for {len(parsed_entries)} student(s) in {subject.name} "
        f"({class_level.name}{sec_str}); skipped {skipped_blank} blank row(s)."
    )


@login_required
@teacher_required
def marks_entry(request):
    """
    Quick Mark Entry View:
    Allows high-speed mark input across CQ, MCQ, and Practical components
    with Enter key navigation, separate component pass validation, and live calculations.
    """
    school = getattr(request, 'school', None)
    has_filter_submission = ('class_level' in request.GET and 'subject' in request.GET) or request.method == 'POST'

    if has_filter_submission:
        form = MarksFilterForm(request.GET or None, school=school)
    else:
        initial_data = {}
        exam_id = request.GET.get('exam')
        if exam_id:
            exam_obj = Exam.objects.filter(get_tenant_school_filter(school), id=exam_id).select_related('session').first()
            if exam_obj:
                initial_data['exam'] = exam_obj
                initial_data['session'] = exam_obj.session
        class_id = request.GET.get('class_level')
        if class_id:
            initial_data['class_level'] = class_id
        group = request.GET.get('group')
        if group:
            initial_data['group'] = group
        form = MarksFilterForm(initial=initial_data, school=school)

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

        # Handle POST actions (Single AJAX Save, Excel/CSV Upload, or Bulk Save)
        if request.method == 'POST':
            action = request.POST.get('action')

            if action == 'upload_marks_file':
                ok, msg = _handle_marks_spreadsheet_upload(
                    request, session, exam_subject, class_level, section, subject
                )
                if is_ajax:
                    return JsonResponse({'success': ok, 'message': msg, 'error': None if ok else msg}, status=200 if ok else 400)
                if ok:
                    messages.success(request, msg)
                else:
                    messages.error(request, msg)
                return redirect(request.get_full_path())

            if action == 'save_single':
                student_id = request.POST.get('student_id')
                roll_number = request.POST.get('roll_number')

                student = None
                curr_enr = None
                if student_id:
                    student = Student.objects.filter(id=student_id).first()
                    if student:
                        curr_enr = StudentEnrollment.objects.filter(
                            session=session, class_level=class_level, student=student
                        ).first()
                elif roll_number:
                    curr_enr = StudentEnrollment.objects.filter(
                        session=session, class_level=class_level, roll_number=roll_number
                    ).first()
                    if curr_enr:
                        student = curr_enr.student

                if not student:
                    return JsonResponse({
                        'success': False,
                        'error': f"Student with Roll #{roll_number or student_id} not found in this class/session."
                    }, status=404)

                # Validate group and subject applicability
                enr_or_std = curr_enr if curr_enr else student
                if not is_student_applicable_for_subject(enr_or_std, subject, class_level=class_level):
                    roll_display = curr_enr.roll_number if curr_enr else (roll_number or student_id)
                    grp_display = f" ({curr_enr.group})" if (curr_enr and curr_enr.group) else ""
                    extra_4th = (
                        f" — selected 4th subject is {curr_enr.fourth_subject.name}"
                        if (curr_enr and getattr(subject, 'is_optional', False) and curr_enr.fourth_subject_id)
                        else ""
                    )
                    return JsonResponse({
                        'success': False,
                        'error': f"Marks cannot be entered for {student.full_name} (Roll #{roll_display}): subject '{subject.name}' is not in their academic group{grp_display}{extra_4th}."
                    }, status=400)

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

                next_enr = None
                if curr_roll is not None:
                    next_candidates = StudentEnrollment.objects.filter(
                        session=session, class_level=class_level, roll_number__gt=curr_roll
                    ).select_related('student', 'section').order_by('roll_number')
                    if section:
                        next_candidates = next_candidates.filter(section=section)
                    for cand in next_candidates:
                        if is_student_applicable_for_subject(cand, subject, class_level=class_level):
                            next_enr = cand
                            break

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

                enrollments_obj_map = {
                    enr.student_id: enr
                    for enr in StudentEnrollment.objects.filter(
                        session=session, class_level=class_level, student_id__in=student_ids
                    ).select_related('student', 'section')
                }
                enrollments_map = {
                    sid: enr.roll_number for sid, enr in enrollments_obj_map.items()
                }

                validation_errors = []
                parsed_entries = []

                for sid in sorted(student_ids):
                    student = Student.objects.filter(id=sid).first()
                    if not student:
                        continue

                    enr = enrollments_obj_map.get(sid)
                    enr_or_std = enr if enr else student
                    roll_no = enrollments_map.get(sid)
                    roll_str = f"Roll #{roll_no}" if roll_no is not None else student.full_name

                    # Validate student belongs to this subject's group / 4th subject / religion
                    if not is_student_applicable_for_subject(enr_or_std, subject, class_level=class_level):
                        grp_str = f" ('{enr.group}')" if (enr and enr.group) else ""
                        extra_4th = (
                            f" (4th subject: {enr.fourth_subject.name})"
                            if (enr and getattr(subject, 'is_optional', False) and enr.fourth_subject_id)
                            else ""
                        )
                        validation_errors.append(f"{roll_str}: Subject '{subject.name}' is not in student's academic group{grp_str}{extra_4th}")
                        continue

                    is_absent = f"absent_{sid}" in request.POST
                    remarks = request.POST.get(f"remarks_{sid}", "").strip()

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

        download_fmt = (request.GET.get('download') or '').strip().lower()
        if request.method == 'GET' and download_fmt in ('xlsx', 'csv'):
            applicable_enrollments = [
                enr for enr in enrollments
                if is_student_applicable_for_subject(enr, subject, class_level=class_level)
            ]
            class_sec = f"{class_level.name} - {section.name}" if section else class_level.name
            safe_sub = subject.name.upper().replace('"', '').replace('/', '-')
            safe_cls = class_sec.replace('"', '').replace('/', '-')
            if download_fmt == 'csv':
                payload = build_marks_csv_bytes(
                    exam_subject, class_level, section, applicable_enrollments, existing_marks
                )
                resp = HttpResponse(payload, content_type='text/csv; charset=utf-8')
                resp['Content-Disposition'] = f'attachment; filename="{safe_cls} - {safe_sub} - marks.csv"'
                return resp
            payload = build_marks_xlsx_bytes(
                exam_subject, class_level, section, applicable_enrollments, existing_marks
            )
            resp = HttpResponse(
                payload,
                content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
            )
            resp['Content-Disposition'] = f'attachment; filename="{safe_cls} - {safe_sub} - marks.xlsx"'
            return resp

        for enr in enrollments:
            # Skip students not applicable for this subject (Religion & Academic Group)
            if not is_student_applicable_for_subject(enr, subject, class_level=class_level):
                continue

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
    from academics.utils import get_class_sections_map
    class_sections_map = get_class_sections_map(school)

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

    # Retrieve teacher's assigned subjects for quick 1-click filter pills
    teacher_assigned_subjects = []
    if request.user.is_authenticated:
        teacher_assigned_subjects = list(
            ClassSubject.objects.filter(teacher=request.user)
            .select_related('class_level', 'section', 'subject')
            .order_by('class_level__numeric_order', 'subject__name')
        )

    context = {
        'form': form,
        'student_rows': student_rows,
        'exam_subject': exam_subject,
        'is_junior_class': is_junior,
        'is_combined_subject': is_combined,
        'students_dict': students_dict,
        'students_json': json.dumps(students_dict),
        'class_subjects_json': json.dumps(class_subjects_map),
        'classes_with_groups_json': json.dumps(classes_with_groups),
        'class_sections_json': json.dumps(class_sections_map),
        'session_exams_json': json.dumps(session_exams_map),
        'teacher_assigned_subjects': teacher_assigned_subjects,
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

    # Permission check: students can only access their own published report cards
    is_user_student = getattr(request.user, 'is_student', False)
    if is_user_student:
        if not exam.is_published:
            messages.error(request, "This examination result has not been published yet.")
            return redirect('student_portal')
        if not (hasattr(request.user, 'student_profile') and request.user.student_profile == student):
            messages.error(request, "You do not have permission to access this report card.")
            return redirect('student_portal')

    enrollment = StudentEnrollment.objects.filter(
        student=student,
        session=exam.session
    ).select_related('class_level', 'section', 'session').first()

    cl = enrollment.class_level if enrollment else None
    marks = get_student_marksheet_marks(student, exam, class_level=cl)
    if not cl and marks:
        cl = marks[0].exam_subject.class_level

    total_obtained = sum(m.marks_obtained for m in marks if not m.is_absent and not getattr(m, 'is_unmarked', False))
    total_full = sum(m.exam_subject.full_marks for m in marks)
    total_pass = sum(m.exam_subject.pass_marks for m in marks)

    # Component totals
    total_cq_obtained = sum(m.cq_marks or Decimal('0.00') for m in marks if not m.is_absent and not getattr(m, 'is_unmarked', False) and m.exam_subject.has_cq)
    total_mcq_obtained = sum(m.mcq_marks or Decimal('0.00') for m in marks if not m.is_absent and not getattr(m, 'is_unmarked', False) and m.exam_subject.has_mcq)
    total_practical_obtained = sum(m.practical_marks or Decimal('0.00') for m in marks if not m.is_absent and not getattr(m, 'is_unmarked', False) and m.exam_subject.has_practical)

    total_cq_full = sum(m.exam_subject.cq_full_marks for m in marks if m.exam_subject.has_cq)
    total_mcq_full = sum(m.exam_subject.mcq_full_marks for m in marks if m.exam_subject.has_mcq)
    total_practical_full = sum(m.exam_subject.practical_full_marks for m in marks if m.exam_subject.has_practical)

    has_any_cq = any(m.exam_subject.has_cq for m in marks)
    has_any_mcq = any(m.exam_subject.has_mcq for m in marks)
    has_any_practical = any(m.exam_subject.has_practical for m in marks)

    overall_percentage = round((float(total_obtained) / float(total_full) * 100), 2) if total_full > 0 else 0.00

    exam_res = calculate_student_exam_result(student, marks, cl)
    all_passed = exam_res['all_passed']
    is_incomplete = exam_res['is_incomplete']
    gpa = float(exam_res['gpa']) if exam_res['gpa'] is not None else 0.00
    overall_grade = exam_res['overall_grade']
    overall_remark = exam_res['overall_remark']
    failed_subjects = exam_res['failed_subjects']
    optional_bonus = exam_res['optional_bonus']

    # Merit position / rankings calculation in section and class
    section_rank = None
    class_rank = None
    total_section_students = 0
    total_class_students = 0

    # Student sequential navigation and search
    nav_students = []
    prev_student = None
    next_student = None
    current_student_index = None
    total_nav_students = 0

    if enrollment and cl:
        class_enrollments = list(StudentEnrollment.objects.filter(
            session=exam.session,
            class_level=cl
        ).select_related('student', 'section'))
        total_class_students = len(class_enrollments)

        section_enrollments = [e for e in class_enrollments if e.section_id == enrollment.section_id]
        total_section_students = len(section_enrollments)

        # Build sequential navigation for staff/teachers
        if not is_user_student:
            nav_enrollments = list(section_enrollments if enrollment.section_id else class_enrollments)
            nav_enrollments.sort(key=lambda e: (
                e.roll_number if e.roll_number is not None else 999999,
                e.student.admission_number or '',
                e.student.full_name or ''
            ))
            total_nav_students = len(nav_enrollments)
            cur_idx = next((i for i, e in enumerate(nav_enrollments) if e.student_id == student.id), -1)
            if cur_idx != -1:
                current_student_index = cur_idx + 1
                if cur_idx > 0:
                    p = nav_enrollments[cur_idx - 1]
                    prev_student = {
                        'id': p.student_id,
                        'student_id': p.student_id,
                        'full_name': p.student.full_name,
                        'roll_number': p.roll_number,
                        'admission_number': p.student.admission_number,
                    }
                if cur_idx < total_nav_students - 1:
                    n = nav_enrollments[cur_idx + 1]
                    next_student = {
                        'id': n.student_id,
                        'student_id': n.student_id,
                        'full_name': n.student.full_name,
                        'roll_number': n.roll_number,
                        'admission_number': n.student.admission_number,
                    }
            for e in nav_enrollments:
                nav_students.append({
                    'id': e.student_id,
                    'student_id': e.student_id,
                    'full_name': e.student.full_name,
                    'roll_number': e.roll_number,
                    'admission_number': e.student.admission_number,
                    'group': e.group or '',
                    'is_current': e.student_id == student.id,
                })

        exam_subjects = ensure_exam_subjects_for_class(exam, cl)
        class_marks = list(StudentMark.objects.filter(
            exam_subject__exam=exam,
            exam_subject__class_level=cl
        ).select_related('exam_subject__subject', 'exam_subject__class_level'))
        link_combined_marks(class_marks, cl)

        marks_by_student = {}
        for m in class_marks:
            marks_by_student.setdefault(m.student_id, []).append(m)

        ranked_students = []
        for enr in class_enrollments:
            s_marks_raw = marks_by_student.get(enr.student_id, [])
            app_es = [es for es in exam_subjects if is_student_applicable_for_subject(enr, es.subject, class_level=cl)]
            s_marks = [m for m in s_marks_raw if is_student_applicable_for_subject(enr, m.exam_subject.subject, class_level=cl)]
            s_res = calculate_student_exam_result(enr.student, s_marks, cl)
            is_inc = s_res['is_incomplete'] or (len(s_marks) < len(app_es))
            b1_marks = float(s_res.get('bangla_1st_marks', 0.0))
            ranked_students.append({
                'student_id': enr.student_id,
                'section_id': enr.section_id,
                'total_obtained': s_res['total_obtained'],
                'is_passed': s_res['all_passed'] and not is_inc,
                'is_incomplete': is_inc,
                'gpa': float(s_res['gpa']) if (s_res['gpa'] is not None and not is_inc) else 0.00,
                'roll_number': enr.roll_number,
                'bangla_1st_marks': b1_marks,
            })

        # Only passed and completed students receive official merit ranks
        passed_and_ranked = [s for s in ranked_students if s['is_passed'] and not s['is_incomplete']]
        passed_and_ranked.sort(key=passing_student_merit_key)

        cur_rank = 1
        for st in passed_and_ranked:
            if st['student_id'] == student.id:
                class_rank = cur_rank
                break
            cur_rank += 1

        sec_rank = 1
        for st in [s for s in passed_and_ranked if s['section_id'] == enrollment.section_id]:
            if st['student_id'] == student.id:
                section_rank = sec_rank
                break
            sec_rank += 1

    # Class Highest and Average stats per subject
    if cl and exam:
        from django.db.models import Max, Avg
        stats_qs = StudentMark.objects.filter(
            exam_subject__exam=exam,
            exam_subject__class_level=cl,
            is_absent=False
        ).values('exam_subject__subject_id').annotate(
            highest=Max('marks_obtained'),
            avg=Avg('marks_obtained')
        )
        stats_map = {
            item['exam_subject__subject_id']: {
                'highest': item['highest'],
                'avg': round(item['avg'], 1) if item['avg'] is not None else None
            }
            for item in stats_qs
        }
        for m in marks:
            st = stats_map.get(m.exam_subject.subject_id)
            m.class_highest = st['highest'] if st else None
            m.class_avg = st['avg'] if st else None

    grade_scales = GradeScale.objects.all().order_by('-min_score')

    context = {
        'student': student,
        'exam': exam,
        'enrollment': enrollment,
        'class_level': cl,
        'marks': marks,
        'is_junior_class': is_junior_class(cl),
        'total_obtained': total_obtained,
        'total_full': total_full,
        'total_pass': total_pass,
        'total_cq_obtained': total_cq_obtained,
        'total_mcq_obtained': total_mcq_obtained,
        'total_practical_obtained': total_practical_obtained,
        'total_cq_full': total_cq_full,
        'total_mcq_full': total_mcq_full,
        'total_practical_full': total_practical_full,
        'has_any_cq': has_any_cq,
        'has_any_mcq': has_any_mcq,
        'has_any_practical': has_any_practical,
        'overall_percentage': overall_percentage,
        'all_passed': all_passed,
        'is_incomplete': is_incomplete,
        'failed_subjects': failed_subjects,
        'optional_bonus': optional_bonus,
        'gpa': gpa,
        'overall_grade': overall_grade,
        'overall_remark': overall_remark,
        'section_rank': section_rank,
        'class_rank': class_rank,
        'total_section_students': total_section_students,
        'total_class_students': total_class_students,
        'grade_scales': grade_scales,
        'nav_students': nav_students,
        'prev_student': prev_student,
        'next_student': next_student,
        'current_student_index': current_student_index,
        'total_nav_students': total_nav_students,
        'is_user_student': is_user_student,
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
def dual_report_card(request, student_id, exam1_id=None, exam2_id=None):
    """
    Renders the marksheets of two examinations side-by-side on a single A4 Landscape page
    for comprehensive comparison, academic tracking, and unified printing.
    """
    student = get_object_or_404(Student, id=student_id)

    # Permission check: students can only access their own report cards
    is_user_student = getattr(request.user, 'is_student', False)
    if is_user_student:
        if not (hasattr(request.user, 'student_profile') and request.user.student_profile == student):
            messages.error(request, "You do not have permission to access this report card.")
            return redirect('student_portal')

    # Student enrollment & session
    enrollment = StudentEnrollment.objects.filter(
        student=student
    ).select_related('class_level', 'section', 'session').order_by('-session__is_current', '-session__start_date').first()

    cl = enrollment.class_level if enrollment else None
    student_session = enrollment.session if enrollment else AcademicSession.objects.filter(is_current=True).first()

    # Available exams for student
    exams_qs = Exam.objects.filter(session=student_session).order_by('start_date', 'id')
    if is_user_student:
        exams_qs = exams_qs.filter(is_published=True)

    available_exams = list(exams_qs)
    if not available_exams:
        available_exams = list(Exam.objects.all().order_by('start_date', 'id'))

    # Resolve exam1
    exam1 = None
    e1_param = exam1_id or request.GET.get('exam1')
    if e1_param:
        exam1 = Exam.objects.filter(id=e1_param).first()
    if not exam1 and available_exams:
        exam1 = available_exams[0]

    # Resolve exam2
    exam2 = None
    e2_param = exam2_id or request.GET.get('exam2')
    if e2_param:
        exam2 = Exam.objects.filter(id=e2_param).first()
    if not exam2:
        if len(available_exams) > 1:
            exam2 = available_exams[1]
        elif available_exams:
            exam2 = available_exams[0]

    def build_exam_marksheet(exam_obj):
        if not exam_obj:
            return None
        marks = get_student_marksheet_marks(student, exam_obj, class_level=cl)
        total_obtained = sum(m.marks_obtained for m in marks if not m.is_absent and not getattr(m, 'is_unmarked', False))
        total_full = sum(m.exam_subject.full_marks for m in marks)
        total_pass = sum(m.exam_subject.pass_marks for m in marks)

        total_cq_obtained = sum(m.cq_marks or Decimal('0.00') for m in marks if not m.is_absent and not getattr(m, 'is_unmarked', False) and m.exam_subject.has_cq)
        total_mcq_obtained = sum(m.mcq_marks or Decimal('0.00') for m in marks if not m.is_absent and not getattr(m, 'is_unmarked', False) and m.exam_subject.has_mcq)
        total_practical_obtained = sum(m.practical_marks or Decimal('0.00') for m in marks if not m.is_absent and not getattr(m, 'is_unmarked', False) and m.exam_subject.has_practical)

        total_cq_full = sum(m.exam_subject.cq_full_marks for m in marks if m.exam_subject.has_cq)
        total_mcq_full = sum(m.exam_subject.mcq_full_marks for m in marks if m.exam_subject.has_mcq)
        total_practical_full = sum(m.exam_subject.practical_full_marks for m in marks if m.exam_subject.has_practical)

        has_any_cq = any(m.exam_subject.has_cq for m in marks)
        has_any_mcq = any(m.exam_subject.has_mcq for m in marks)
        has_any_practical = any(m.exam_subject.has_practical for m in marks)

        overall_percentage = round((float(total_obtained) / float(total_full) * 100), 2) if total_full > 0 else 0.00
        exam_res = calculate_student_exam_result(student, marks, cl)

        # Section and class ranks
        section_rank = None
        class_rank = None
        if enrollment and cl:
            all_enrollments = list(StudentEnrollment.objects.filter(session=exam_obj.session, class_level=cl).select_related('student'))
            all_st_marks = list(StudentMark.objects.filter(exam_subject__exam=exam_obj, student__in=[e.student for e in all_enrollments]).select_related('exam_subject__subject', 'exam_subject__class_level'))
            link_combined_marks(all_st_marks, cl)
            st_marks_map = {}
            for m in all_st_marks:
                st_marks_map.setdefault(m.student_id, []).append(m)

            rankings = []
            for e in all_enrollments:
                st_m = st_marks_map.get(e.student_id, [])
                r = calculate_student_exam_result(e.student, st_m, cl)
                tot = sum(m.marks_obtained for m in st_m if not m.is_absent and not getattr(m, 'is_unmarked', False))
                b1_marks = float(r.get('bangla_1st_marks', 0.0))
                rankings.append({
                    'student_id': e.student_id,
                    'section_id': e.section_id,
                    'is_passed': r['all_passed'] and not r['is_incomplete'],
                    'gpa': float(r['gpa'] or 0.00),
                    'total': float(tot),
                    'bangla_1st_marks': b1_marks,
                    'roll_number': e.roll_number,
                })
            passed_rankings = [x for x in rankings if x['is_passed']]
            passed_rankings.sort(key=passing_student_merit_key)
            class_ranks = {item['student_id']: idx for idx, item in enumerate(passed_rankings, start=1)}
            class_rank = class_ranks.get(student.id, '-')

            sec_passed = [x for x in passed_rankings if x['section_id'] == enrollment.section_id]
            sec_ranks = {item['student_id']: idx for idx, item in enumerate(sec_passed, start=1)}
            section_rank = sec_ranks.get(student.id, '-')

        # Compute Class Highest & Average for this exam and class
        if cl and exam_obj:
            from django.db.models import Max, Avg
            stats_qs = StudentMark.objects.filter(
                exam_subject__exam=exam_obj,
                exam_subject__class_level=cl,
                is_absent=False
            ).values('exam_subject__subject_id').annotate(
                highest=Max('marks_obtained'),
                avg=Avg('marks_obtained')
            )
            stats_map = {
                item['exam_subject__subject_id']: {
                    'highest': item['highest'],
                    'avg': round(item['avg'], 1) if item['avg'] is not None else None
                }
                for item in stats_qs
            }
            for m in marks:
                st = stats_map.get(m.exam_subject.subject_id)
                m.class_highest = st['highest'] if st else None
                m.class_avg = st['avg'] if st else None

        return {
            'exam': exam_obj,
            'marks': marks,
            'total_obtained': total_obtained,
            'total_full': total_full,
            'total_pass': total_pass,
            'total_cq_obtained': total_cq_obtained,
            'total_mcq_obtained': total_mcq_obtained,
            'total_practical_obtained': total_practical_obtained,
            'total_cq_full': total_cq_full,
            'total_mcq_full': total_mcq_full,
            'total_practical_full': total_practical_full,
            'has_any_cq': has_any_cq,
            'has_any_mcq': has_any_mcq,
            'has_any_practical': has_any_practical,
            'overall_percentage': overall_percentage,
            'all_passed': exam_res['all_passed'],
            'is_incomplete': exam_res['is_incomplete'],
            'failed_subjects': exam_res['failed_subjects'],
            'optional_bonus': exam_res['optional_bonus'],
            'gpa': float(exam_res['gpa']) if exam_res['gpa'] is not None else None,
            'overall_grade': exam_res['overall_grade'],
            'overall_remark': exam_res['overall_remark'],
            'section_rank': section_rank,
            'class_rank': class_rank,
        }

    marksheet1 = build_exam_marksheet(exam1)
    marksheet2 = build_exam_marksheet(exam2)

    # Subject-by-subject delta between Exam 1 and Exam 2
    if marksheet1 and marksheet2:
        m1_by_sub = {m.exam_subject.subject_id: m for m in marksheet1['marks']}
        for m2 in marksheet2['marks']:
            m1 = m1_by_sub.get(m2.exam_subject.subject_id)
            if m1 and not m1.is_absent and not m2.is_absent and not getattr(m1, 'is_unmarked', False) and not getattr(m2, 'is_unmarked', False):
                m2.subject_marks_diff = round(m2.marks_obtained - m1.marks_obtained, 1)
            else:
                m2.subject_marks_diff = None

    # Student navigation
    nav_students = []
    prev_student = None
    next_student = None
    current_student_index = None
    total_nav_students = 0

    if enrollment and cl and not is_user_student:
        nav_enrollments = list(StudentEnrollment.objects.filter(
            session=student_session,
            class_level=cl,
            section=enrollment.section
        ).select_related('student', 'section').order_by('roll_number'))
        total_nav_students = len(nav_enrollments)
        cur_idx = next((i for i, e in enumerate(nav_enrollments) if e.student_id == student.id), -1)
        if cur_idx != -1:
            current_student_index = cur_idx + 1
            if cur_idx > 0:
                p = nav_enrollments[cur_idx - 1]
                prev_student = {'id': p.student_id, 'full_name': p.student.full_name, 'roll_number': p.roll_number}
            if cur_idx < total_nav_students - 1:
                n = nav_enrollments[cur_idx + 1]
                next_student = {'id': n.student_id, 'full_name': n.student.full_name, 'roll_number': n.roll_number}
        for e in nav_enrollments:
            nav_students.append({'id': e.student_id, 'full_name': e.student.full_name, 'roll_number': e.roll_number})

    # Progress analysis between exams (if both have GPA)
    gpa_diff = None
    marks_diff = None
    if marksheet1 and marksheet2 and marksheet1['gpa'] is not None and marksheet2['gpa'] is not None:
        gpa_diff = round(marksheet2['gpa'] - marksheet1['gpa'], 2)
        marks_diff = round(marksheet2['total_obtained'] - marksheet1['total_obtained'], 2)

    school = SchoolSetting.objects.first()
    grade_scales = list(GradeScale.objects.all().order_by('-min_score'))

    context = {
        'student': student,
        'enrollment': enrollment,
        'class_level': cl,
        'school': school,
        'available_exams': available_exams,
        'exam1': exam1,
        'exam2': exam2,
        'marksheet1': marksheet1,
        'marksheet2': marksheet2,
        'gpa_diff': gpa_diff,
        'marks_diff': marks_diff,
        'grade_scales': grade_scales,
        'nav_students': nav_students,
        'prev_student': prev_student,
        'next_student': next_student,
        'current_student_index': current_student_index,
        'total_nav_students': total_nav_students,
        'is_user_student': is_user_student,
    }
    return render(request, 'examinations/dual_report_card.html', context)


@login_required
def batch_report_cards(request, exam_id, class_level_id):
    """
    Batch Marksheets View:
    Renders all student report cards for a class/section sequentially on single-page A4
    cards with page breaks, allowing one-click browser batch printing or PDF export.
    """
    exam = get_object_or_404(Exam, id=exam_id)
    class_level = get_object_or_404(ClassLevel, id=class_level_id)
    section_id = request.GET.get('section')
    section = None
    if section_id:
        section = get_object_or_404(Section, id=section_id)

    # Permission check: students cannot access batch report cards
    if getattr(request.user, 'is_student', False):
        messages.error(request, "Students cannot access batch report cards.")
        return redirect('student_portal')

    filter_kwargs = {
        'session': exam.session,
        'class_level': class_level,
    }
    if section:
        filter_kwargs['section'] = section

    enrollments = list(StudentEnrollment.objects.filter(
        **filter_kwargs
    ).select_related('student', 'section', 'session', 'class_level').order_by('roll_number'))

    grade_scales = list(GradeScale.objects.all().order_by('-min_score'))

    exam_subjects = ensure_exam_subjects_for_class(exam, class_level)
    class_marks = list(StudentMark.objects.filter(
        exam_subject__exam=exam,
        exam_subject__class_level=class_level
    ).select_related('exam_subject__subject', 'exam_subject__class_level'))
    link_combined_marks(class_marks, class_level)

    marks_by_student = {}
    for m in class_marks:
        marks_by_student.setdefault(m.student_id, []).append(m)

    # Compute rankings for merit placement
    ranked_students = []
    for enr in enrollments:
        s_marks_raw = marks_by_student.get(enr.student_id, [])
        app_es = [es for es in exam_subjects if is_student_applicable_for_subject(enr, es.subject, class_level=class_level)]
        s_marks = [m for m in s_marks_raw if is_student_applicable_for_subject(enr, m.exam_subject.subject, class_level=class_level)]
        s_res = calculate_student_exam_result(enr.student, s_marks, class_level)
        is_inc = s_res['is_incomplete'] or (len(s_marks) < len(app_es))
        b1_marks = float(s_res.get('bangla_1st_marks', 0.0))
        ranked_students.append({
            'student_id': enr.student_id,
            'section_id': enr.section_id,
            'total_obtained': s_res['total_obtained'],
            'is_passed': s_res['all_passed'] and not is_inc,
            'is_incomplete': is_inc,
            'gpa': float(s_res['gpa']) if (s_res['gpa'] is not None and not is_inc) else 0.00,
            'roll_number': enr.roll_number,
            'bangla_1st_marks': b1_marks,
        })

    passed_and_ranked = [s for s in ranked_students if s['is_passed'] and not s['is_incomplete']]
    passed_and_ranked.sort(key=passing_student_merit_key)

    class_rank_map = {}
    for idx, st in enumerate(passed_and_ranked, start=1):
        class_rank_map[st['student_id']] = idx

    section_rank_map = {}
    if section:
        sec_ranked = [s for s in passed_and_ranked if s['section_id'] == section.id]
        for idx, st in enumerate(sec_ranked, start=1):
            section_rank_map[st['student_id']] = idx
    else:
        sec_groups = {}
        for s in passed_and_ranked:
            sec_groups.setdefault(s['section_id'], []).append(s)
        for s_id, s_list in sec_groups.items():
            for idx, st in enumerate(s_list, start=1):
                section_rank_map[st['student_id']] = idx

    student_cards = []
    for enr in enrollments:
        student = enr.student
        cl = class_level
        marks = get_student_marksheet_marks(student, exam, class_level=cl)

        total_obtained = sum(m.marks_obtained for m in marks if not m.is_absent and not getattr(m, 'is_unmarked', False))
        total_full = sum(m.exam_subject.full_marks for m in marks)
        total_pass = sum(m.exam_subject.pass_marks for m in marks)

        total_cq_obtained = sum(m.cq_marks or Decimal('0.00') for m in marks if not m.is_absent and not getattr(m, 'is_unmarked', False) and m.exam_subject.has_cq)
        total_mcq_obtained = sum(m.mcq_marks or Decimal('0.00') for m in marks if not m.is_absent and not getattr(m, 'is_unmarked', False) and m.exam_subject.has_mcq)
        total_practical_obtained = sum(m.practical_marks or Decimal('0.00') for m in marks if not m.is_absent and not getattr(m, 'is_unmarked', False) and m.exam_subject.has_practical)

        total_cq_full = sum(m.exam_subject.cq_full_marks for m in marks if m.exam_subject.has_cq)
        total_mcq_full = sum(m.exam_subject.mcq_full_marks for m in marks if m.exam_subject.has_mcq)
        total_practical_full = sum(m.exam_subject.practical_full_marks for m in marks if m.exam_subject.has_practical)

        overall_percentage = round((float(total_obtained) / float(total_full) * 100), 2) if total_full > 0 else 0.00
        exam_res = calculate_student_exam_result(student, marks, cl)

        student_cards.append({
            'student': student,
            'enrollment': enr,
            'class_level': cl,
            'marks': marks,
            'is_junior_class': is_junior_class(cl),
            'total_obtained': total_obtained,
            'total_full': total_full,
            'total_pass': total_pass,
            'total_cq_obtained': total_cq_obtained,
            'total_mcq_obtained': total_mcq_obtained,
            'total_practical_obtained': total_practical_obtained,
            'total_cq_full': total_cq_full,
            'total_mcq_full': total_mcq_full,
            'total_practical_full': total_practical_full,
            'has_any_cq': any(m.exam_subject.has_cq for m in marks),
            'has_any_mcq': any(m.exam_subject.has_mcq for m in marks),
            'has_any_practical': any(m.exam_subject.has_practical for m in marks),
            'overall_percentage': overall_percentage,
            'all_passed': exam_res['all_passed'],
            'is_incomplete': exam_res['is_incomplete'],
            'failed_subjects': exam_res['failed_subjects'],
            'optional_bonus': exam_res['optional_bonus'],
            'gpa': float(exam_res['gpa']) if exam_res['gpa'] is not None else 0.00,
            'overall_grade': exam_res['overall_grade'],
            'overall_remark': exam_res['overall_remark'],
            'section_rank': section_rank_map.get(student.id),
            'class_rank': class_rank_map.get(student.id),
            'total_section_students': len([e for e in enrollments if e.section_id == enr.section_id]),
            'total_class_students': len(enrollments),
        })

    context = {
        'exam': exam,
        'class_level': class_level,
        'section': section,
        'student_cards': student_cards,
        'grade_scales': grade_scales,
    }
    return render(request, 'examinations/batch_report_cards.html', context)


@login_required
@teacher_required
def tabulation_sheet(request):
    school = getattr(request, 'school', None)
    has_filter_submission = any(k for k in request.GET.keys() if k not in ('tab', 'public', 'school_view'))
    form = TabulationFilterForm(request.GET if has_filter_submission else None, school=school)
    student_rows = []
    exam_subjects = []
    stats = {}
    exam = None
    class_level = None
    section = None
    has_any_cq = False
    has_any_mcq = False
    has_any_practical = False

    if form.is_valid():
        exam = form.cleaned_data['exam']
        class_level = form.cleaned_data['class_level']
        section = form.cleaned_data['section']

        exam_subjects = ensure_exam_subjects_for_class(exam, class_level)

        tabulation_columns = build_tabulation_columns(exam_subjects, class_level=class_level)

        has_any_cq = any(c['has_cq'] for c in tabulation_columns)
        has_any_mcq = any(c['has_mcq'] for c in tabulation_columns)
        has_any_practical = any(c['has_practical'] for c in tabulation_columns)

        enrollments = list(StudentEnrollment.objects.filter(
            session=exam.session,
            class_level=class_level,
            section=section
        ).select_related('student').order_by('roll_number'))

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
        grade_counts = {'A+': 0, 'A': 0, 'A-': 0, 'B': 0, 'C': 0, 'D': 0, 'F': 0}
        highest_score = Decimal('0.00')

        for enr in enrollments:
            student = enr.student
            sub_marks = []
            student_total = Decimal('0.00')
            is_student_passed = True
            student_mark_objs = []

            # Determine applicable subjects across tabulation columns
            student_applicable_subjects = []
            for col in tabulation_columns:
                matching_es = next((es for es in col['exam_subjects'] if is_student_applicable_for_subject(enr, es.subject, class_level=class_level)), None)
                if not matching_es:
                    for es in col['exam_subjects']:
                        if (student.id, es.id) in marks_map:
                            matching_es = es
                            break
                if matching_es:
                    student_applicable_subjects.append(matching_es)

            student_total_full = sum(es.full_marks for es in student_applicable_subjects)

            for col in tabulation_columns:
                matching_es = next((es for es in col['exam_subjects'] if is_student_applicable_for_subject(enr, es.subject, class_level=class_level)), None)
                if not matching_es:
                    for es in col['exam_subjects']:
                        if (student.id, es.id) in marks_map:
                            matching_es = es
                            break

                if not matching_es:
                    sub_marks.append({
                        'cq': '-',
                        'mcq': '-',
                        'practical': '-',
                        'score': 'N/A',
                        'grade': 'N/A',
                        'gp': 0.0,
                        'passed': True,
                        'has_cq': False,
                        'has_mcq': False,
                        'has_practical': False,
                        'is_absent': False,
                        'not_applicable': True,
                        'subject_short': '',
                        'subject_name': '',
                    })
                    continue

                mark_obj = marks_map.get((student.id, matching_es.id))
                subject_short = get_tabulation_subject_short_name(matching_es.subject) if col['is_combined'] else ''
                subject_name = matching_es.subject.name
                if mark_obj:
                    student_mark_objs.append(mark_obj)
                    if mark_obj.is_absent:
                        sub_marks.append({
                            'cq': '-',
                            'mcq': '-',
                            'practical': '-',
                            'score': 'Abs',
                            'grade': 'Abs',
                            'gp': 0.0,
                            'passed': False,
                            'has_cq': matching_es.has_cq,
                            'has_mcq': matching_es.has_mcq,
                            'has_practical': matching_es.has_practical,
                            'is_absent': True,
                            'not_applicable': False,
                            'subject_short': subject_short,
                            'subject_name': subject_name,
                        })
                        is_student_passed = False
                    else:
                        student_total += mark_obj.marks_obtained
                        grade = mark_obj.get_grade()
                        gp = float(mark_obj.get_grade_point())
                        passed = mark_obj.is_passed
                        if not passed:
                            is_student_passed = False

                        cq_val = math.ceil(float(mark_obj.cq_marks)) if mark_obj.cq_marks is not None and matching_es.has_cq else ('-' if not matching_es.has_cq else 0)
                        mcq_val = math.ceil(float(mark_obj.mcq_marks)) if mark_obj.mcq_marks is not None and matching_es.has_mcq else ('-' if not matching_es.has_mcq else 0)
                        prac_val = math.ceil(float(mark_obj.practical_marks)) if mark_obj.practical_marks is not None and matching_es.has_practical else ('-' if not matching_es.has_practical else 0)
                        score_val = math.ceil(float(mark_obj.marks_obtained)) if mark_obj.marks_obtained is not None else 0

                        sub_marks.append({
                            'cq': cq_val,
                            'mcq': mcq_val,
                            'practical': prac_val,
                            'score': score_val,
                            'grade': grade,
                            'gp': gp,
                            'passed': passed,
                            'has_cq': matching_es.has_cq,
                            'has_mcq': matching_es.has_mcq,
                            'has_practical': matching_es.has_practical,
                            'is_absent': False,
                            'not_applicable': False,
                            'subject_short': subject_short,
                            'subject_name': subject_name,
                        })
                else:
                    sub_marks.append({
                        'cq': '-',
                        'mcq': '-',
                        'practical': '-',
                        'score': '-',
                        'grade': '-',
                        'gp': 0.0,
                        'passed': False,
                        'has_cq': matching_es.has_cq,
                        'has_mcq': matching_es.has_mcq,
                        'has_practical': matching_es.has_practical,
                        'is_absent': False,
                        'not_applicable': False,
                        'subject_short': subject_short,
                        'subject_name': subject_name,
                    })
                    is_student_passed = False

            s_res = calculate_student_exam_result(student, student_mark_objs, class_level)
            pct = round((float(student_total) / float(student_total_full) * 100), 2) if student_total_full > 0 else 0.0
            gpa = float(s_res['gpa']) if s_res['gpa'] is not None else 0.00

            has_subjects = bool(student_applicable_subjects)
            overall_pass = s_res['all_passed'] and is_student_passed and has_subjects
            is_incomplete = s_res['is_incomplete']
            if is_incomplete:
                overall_grade = '-'
                overall_remark = 'Incomplete'
            elif overall_pass:
                overall_grade = s_res['overall_grade']
                overall_remark = s_res['overall_remark']
            else:
                overall_grade = 'F'
                overall_remark = 'Fail'

            if overall_pass:
                passed_count += 1
            else:
                failed_count += 1

            if overall_grade in grade_counts:
                grade_counts[overall_grade] += 1
            else:
                grade_counts['F'] += 1

            all_gpas.append(float(gpa) if gpa is not None else 0.0)
            if student_total > highest_score:
                highest_score = student_total

            student_rows.append({
                'enrollment': enr,
                'student': student,
                'sub_marks': sub_marks,
                'total_obtained': math.ceil(float(student_total)),
                'percentage': pct,
                'gpa': gpa,
                'overall_grade': overall_grade,
                'overall_remark': overall_remark,
                'is_passed': overall_pass,
                'is_incomplete': is_incomplete,
                'bangla_1st_marks': float(s_res.get('bangla_1st_marks', 0.0)),
                'failed_count': len(s_res.get('failed_subjects', [])),
            })

        # Calculate ranks: passed students ranked by GPA desc, then total desc, then Bangla 1st desc, then roll asc
        passed_rows = [r for r in student_rows if r['is_passed'] and not r['is_incomplete']]
        passed_rows.sort(key=passing_student_merit_key)
        for rank_idx, r in enumerate(passed_rows, start=1):
            r['rank'] = rank_idx
            r['merit_serial'] = rank_idx

        # Failed rows ranked by fewer failing subjects, then total desc, then Bangla 1st desc, then roll asc
        failed_rows = [r for r in student_rows if not r['is_passed'] or r['is_incomplete']]
        failed_rows.sort(key=failing_student_merit_key)
        for f_idx, r in enumerate(failed_rows, start=1):
            r['rank'] = '-'
            r['merit_serial'] = len(passed_rows) + f_idx
            r['failing_serial'] = f_idx

        student_rows = passed_rows + failed_rows

        total_students = len(enrollments)
        pass_rate = round((passed_count / total_students * 100), 1) if total_students > 0 else 0.0
        avg_gpa = round(sum(float(x) for x in all_gpas) / len(all_gpas), 2) if all_gpas else 0.00

        stats = {
            'total_students': total_students,
            'passed_count': passed_count,
            'failed_count': failed_count,
            'pass_rate': pass_rate,
            'avg_gpa': avg_gpa,
            'total_full_marks': total_class_full,
            'highest_score': math.ceil(float(highest_score)),
            'grade_distribution': [{'grade': k, 'count': grade_counts.get(k, 0)} for k in ['A+', 'A', 'A-', 'B', 'C', 'D', 'F']],
        }

        # Calculate subject-wise performance summaries for table footer
        subject_summaries = []
        for col_idx, col in enumerate(tabulation_columns):
            scores = []
            pass_cnt = 0
            fail_cnt = 0
            abs_cnt = 0
            for r in student_rows:
                if col_idx < len(r['sub_marks']):
                    sm = r['sub_marks'][col_idx]
                    if sm.get('not_applicable'):
                        continue
                    if sm.get('is_absent'):
                        abs_cnt += 1
                        fail_cnt += 1
                    elif isinstance(sm.get('score'), (int, float, Decimal)):
                        sc = float(sm['score'])
                        scores.append(sc)
                        if sm.get('passed'):
                            pass_cnt += 1
                        else:
                            fail_cnt += 1
            highest_sub = max(scores) if scores else '-'
            avg_sub = round(sum(scores) / len(scores), 1) if scores else '-'
            subject_summaries.append({
                'highest': int(highest_sub) if isinstance(highest_sub, (int, float)) and highest_sub % 1 == 0 else highest_sub,
                'average': avg_sub,
                'pass_count': pass_cnt,
                'fail_count': fail_cnt,
                'absent_count': abs_cnt,
                'total_appeared': len(scores) + abs_cnt,
            })

    from academics.utils import get_class_sections_map
    sections_by_class_json = json.dumps(get_class_sections_map(school))

    context = {
        'form': form,
        'exam': exam,
        'class_level': class_level,
        'section': section,
        'exam_subjects': exam_subjects,
        'tabulation_columns': tabulation_columns if 'tabulation_columns' in locals() else [],
        'student_rows': student_rows,
        'stats': stats,
        'subject_summaries': subject_summaries if 'subject_summaries' in locals() else [],
        'has_any_cq': has_any_cq,
        'has_any_mcq': has_any_mcq,
        'has_any_practical': has_any_practical,
        'sections_by_class_json': sections_by_class_json,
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

    exam_subjects = ensure_exam_subjects_for_class(exam, class_level)

    tabulation_columns = build_tabulation_columns(exam_subjects, class_level=class_level)

    enrollments = list(StudentEnrollment.objects.filter(
        session=exam.session, class_level=class_level, section=section
    ).select_related('student').order_by('roll_number'))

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
    header = ['Roll', 'Student Name', 'Admission No', 'Group']
    for col in tabulation_columns:
        cname = col['name']
        if col['is_combined']:
            if col['has_practical']:
                header.extend([
                    f"{cname} Subject",
                    f"{cname} CQ",
                    f"{cname} MCQ",
                    f"{cname} PR",
                    f"{cname} Total",
                    f"{cname} GP",
                    f"{cname} Grade"
                ])
            elif col['has_cq'] or col['has_mcq']:
                header.extend([
                    f"{cname} Subject",
                    f"{cname} CQ",
                    f"{cname} MCQ",
                    f"{cname} Total",
                    f"{cname} GP",
                    f"{cname} Grade"
                ])
            else:
                header.extend([
                    f"{cname} Subject",
                    f"{cname} Total",
                    f"{cname} GP",
                    f"{cname} Grade"
                ])
        else:
            es = col['exam_subjects'][0]
            if col['has_practical']:
                header.extend([
                    f"{cname} CQ ({es.cq_full_marks:g})",
                    f"{cname} MCQ ({es.mcq_full_marks:g})",
                    f"{cname} PR ({es.practical_full_marks:g})",
                    f"{cname} Total ({es.full_marks:g})",
                    f"{cname} GP",
                    f"{cname} Grade"
                ])
            elif col['has_cq'] or col['has_mcq']:
                header.extend([
                    f"{cname} CQ ({es.cq_full_marks:g})",
                    f"{cname} MCQ ({es.mcq_full_marks:g})",
                    f"{cname} Total ({es.full_marks:g})",
                    f"{cname} GP",
                    f"{cname} Grade"
                ])
            else:
                header.extend([
                    f"{cname} Total ({es.full_marks:g})",
                    f"{cname} GP",
                    f"{cname} Grade"
                ])
    header.extend(['Total Obtained', 'Percentage', 'GPA', 'Overall Grade', 'Status', 'Merit Rank'])
    writer.writerow(header)

    student_records = []
    for enr in enrollments:
        st = enr.student
        student_total = 0.0
        student_mark_objs = []
        is_passed = True
        sub_row_data = []

        student_applicable_subjects = []
        for col in tabulation_columns:
            matching_es = next((es for es in col['exam_subjects'] if is_student_applicable_for_subject(enr, es.subject, class_level=class_level)), None)
            if not matching_es:
                for es in col['exam_subjects']:
                    if (st.id, es.id) in marks_map:
                        matching_es = es
                        break
            if matching_es:
                student_applicable_subjects.append(matching_es)

        student_total_full = sum(es.full_marks for es in student_applicable_subjects)

        for col in tabulation_columns:
            matching_es = next((es for es in col['exam_subjects'] if is_student_applicable_for_subject(enr, es.subject, class_level=class_level)), None)
            if not matching_es:
                for es in col['exam_subjects']:
                    if (st.id, es.id) in marks_map:
                        matching_es = es
                        break

            if not matching_es:
                if col['is_combined']:
                    if col['has_practical']:
                        sub_row_data.extend(['N/A', 'N/A', 'N/A', 'N/A', 'N/A', '0.00', 'N/A'])
                    elif col['has_cq'] or col['has_mcq']:
                        sub_row_data.extend(['N/A', 'N/A', 'N/A', 'N/A', '0.00', 'N/A'])
                    else:
                        sub_row_data.extend(['N/A', 'N/A', '0.00', 'N/A'])
                else:
                    if col['has_practical']:
                        sub_row_data.extend(['N/A', 'N/A', 'N/A', 'N/A', '0.00', 'N/A'])
                    elif col['has_cq'] or col['has_mcq']:
                        sub_row_data.extend(['N/A', 'N/A', 'N/A', '0.00', 'N/A'])
                    else:
                        sub_row_data.extend(['N/A', '0.00', 'N/A'])
                continue

            m = marks_map.get((st.id, matching_es.id))
            short_name = get_short_subject_name(matching_es.subject)
            if m:
                student_mark_objs.append(m)
                if m.is_absent:
                    is_passed = False
                    if col['is_combined']:
                        if col['has_practical']:
                            sub_row_data.extend([short_name, 'Abs', 'Abs', 'Abs', 'Absent', '0.00', 'Abs'])
                        elif col['has_cq'] or col['has_mcq']:
                            sub_row_data.extend([short_name, 'Abs', 'Abs', 'Absent', '0.00', 'Abs'])
                        else:
                            sub_row_data.extend([short_name, 'Absent', '0.00', 'Abs'])
                    else:
                        if col['has_practical']:
                            sub_row_data.extend(['Abs', 'Abs', 'Abs', 'Absent', '0.00', 'Abs'])
                        elif col['has_cq'] or col['has_mcq']:
                            sub_row_data.extend(['Abs', 'Abs', 'Absent', '0.00', 'Abs'])
                        else:
                            sub_row_data.extend(['Absent', '0.00', 'Abs'])
                else:
                    student_total += float(m.marks_obtained)
                    if not m.is_passed:
                        is_passed = False

                    cq_str = f"{m.cq_marks:g}" if m.cq_marks is not None and matching_es.has_cq else ("-" if not matching_es.has_cq else "0")
                    mcq_str = f"{m.mcq_marks:g}" if m.mcq_marks is not None and matching_es.has_mcq else ("-" if not matching_es.has_mcq else "0")
                    prac_str = f"{m.practical_marks:g}" if m.practical_marks is not None and matching_es.has_practical else ("-" if not matching_es.has_practical else "0")

                    if col['is_combined']:
                        if col['has_practical']:
                            sub_row_data.extend([
                                short_name, cq_str, mcq_str, prac_str,
                                f"{m.marks_obtained:g}",
                                f"{float(m.get_grade_point()):.2f}",
                                m.get_grade()
                            ])
                        elif col['has_cq'] or col['has_mcq']:
                            sub_row_data.extend([
                                short_name, cq_str, mcq_str,
                                f"{m.marks_obtained:g}",
                                f"{float(m.get_grade_point()):.2f}",
                                m.get_grade()
                            ])
                        else:
                            sub_row_data.extend([
                                short_name,
                                f"{m.marks_obtained:g}",
                                f"{float(m.get_grade_point()):.2f}",
                                m.get_grade()
                            ])
                    else:
                        if col['has_practical']:
                            sub_row_data.extend([
                                cq_str, mcq_str, prac_str,
                                f"{m.marks_obtained:g}",
                                f"{float(m.get_grade_point()):.2f}",
                                m.get_grade()
                            ])
                        elif col['has_cq'] or col['has_mcq']:
                            sub_row_data.extend([
                                cq_str, mcq_str,
                                f"{m.marks_obtained:g}",
                                f"{float(m.get_grade_point()):.2f}",
                                m.get_grade()
                            ])
                        else:
                            sub_row_data.extend([
                                f"{m.marks_obtained:g}",
                                f"{float(m.get_grade_point()):.2f}",
                                m.get_grade()
                            ])
            else:
                is_passed = False
                if col['is_combined']:
                    if col['has_practical']:
                        sub_row_data.extend([short_name, '-', '-', '-', '-', '0.00', '-'])
                    elif col['has_cq'] or col['has_mcq']:
                        sub_row_data.extend([short_name, '-', '-', '-', '0.00', '-'])
                    else:
                        sub_row_data.extend([short_name, '-', '0.00', '-'])
                else:
                    if col['has_practical']:
                        sub_row_data.extend(['-', '-', '-', '-', '0.00', '-'])
                    elif col['has_cq'] or col['has_mcq']:
                        sub_row_data.extend(['-', '-', '-', '0.00', '-'])
                    else:
                        sub_row_data.extend(['-', '0.00', '-'])

        s_res = calculate_student_exam_result(st, student_mark_objs, class_level)
        pct = round((student_total / float(student_total_full) * 100), 2) if student_total_full > 0 else 0.0
        gpa = float(s_res['gpa']) if s_res['gpa'] is not None else 0.00
        overall_pass = s_res['all_passed'] and is_passed and bool(student_applicable_subjects)
        is_incomplete = s_res['is_incomplete']
        if is_incomplete:
            overall_grade = '-'
        elif overall_pass:
            overall_grade = s_res['overall_grade']
        else:
            overall_grade = 'F'

        student_records.append({
            'roll': enr.roll_number,
            'name': st.full_name,
            'admission_no': st.admission_number,
            'group': enr.group or '-',
            'sub_data': sub_row_data,
            'total': student_total,
            'pct': pct,
            'gpa': gpa,
            'grade': overall_grade,
            'is_passed': overall_pass,
            'is_incomplete': is_incomplete,
        })

    # Compute ranks: only passed and complete students
    passed_records = [r for r in student_records if r['is_passed'] and not r['is_incomplete']]
    passed_records.sort(key=lambda x: (-float(x['gpa']), -float(x['total']), x['roll']))
    for idx, r in enumerate(passed_records, start=1):
        r['rank'] = idx
    for r in student_records:
        if not r['is_passed'] or r['is_incomplete']:
            r['rank'] = '-'

    for r in student_records:
        row = [r['roll'], r['name'], r['admission_no'], r['group']]
        row.extend(r['sub_data'])
        row.extend([
            r['total'],
            f"{r['pct']}%",
            f"{r['gpa']:.2f}",
            r['grade'],
            'PASSED' if r['is_passed'] else 'FAILED',
            r['rank']
        ])
        writer.writerow(row)

    return response


@login_required
@teacher_required
def result_sheet(request):
    """
    Official Class / Section Result Sheet & Merit Gazette View:
    Displays ranked merit list with roll, student name, admission number, group,
    total marks, percentage, GPA, total grade, result status, and failed subject details.
    """
    school = getattr(request, 'school', None)
    has_filter_submission = any(k for k in request.GET.keys() if k not in ('tab', 'public', 'school_view'))
    form = ResultSheetFilterForm(request.GET if has_filter_submission else None, school=school)
    student_rows = []
    stats = {}
    exam = None
    class_level = None
    section = None
    selected_group = ''
    selected_status = ''

    if form.is_valid():
        exam = form.cleaned_data['exam']
        class_level = form.cleaned_data['class_level']
        section = form.cleaned_data.get('section')
        selected_group = form.cleaned_data.get('group') or ''
        selected_status = form.cleaned_data.get('status') or ''

        exam_subjects = ensure_exam_subjects_for_class(exam, class_level)

        enrollment_filter = {
            'session': exam.session,
            'class_level': class_level,
        }
        if section:
            enrollment_filter['section'] = section
        if selected_group:
            enrollment_filter['group'] = selected_group

        enrollments = list(StudentEnrollment.objects.filter(
            **enrollment_filter
        ).select_related('student', 'section').order_by('roll_number'))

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
        grade_counts = {'A+': 0, 'A': 0, 'A-': 0, 'B': 0, 'C': 0, 'D': 0, 'F': 0}
        highest_score = Decimal('0.00')

        raw_student_data = []

        for enr in enrollments:
            student = enr.student
            student_total = Decimal('0.00')
            student_mark_objs = []
            is_student_passed = True
            failed_subjects = []
            student_applicable_subjects = [es for es in exam_subjects if is_student_applicable_for_subject(enr, es.subject, class_level=class_level)]
            student_total_full = sum(es.full_marks for es in student_applicable_subjects)

            for es in student_applicable_subjects:
                mark_obj = marks_map.get((student.id, es.id))
                if mark_obj:
                    student_mark_objs.append(mark_obj)
                    if mark_obj.is_absent:
                        is_student_passed = False
                        failed_subjects.append(f"{es.subject.name} (Absent)")
                    else:
                        student_total += mark_obj.marks_obtained
                        if not mark_obj.is_passed:
                            is_student_passed = False
                            reasons = mark_obj.failure_reasons
                            reason_text = f" ({', '.join(reasons)})" if reasons else ""
                            failed_subjects.append(f"{es.subject.name}{reason_text}")
                else:
                    is_student_passed = False
                    failed_subjects.append(f"{es.subject.name} (No marks)")

            s_res = calculate_student_exam_result(student, student_mark_objs, class_level)
            pct = round((float(student_total) / float(student_total_full) * 100), 2) if student_total_full > 0 else 0.0
            gpa = float(s_res['gpa']) if s_res['gpa'] is not None else 0.00

            has_subjects = bool(student_applicable_subjects)
            overall_pass = s_res['all_passed'] and is_student_passed and has_subjects
            is_incomplete = s_res['is_incomplete']
            if is_incomplete:
                overall_grade = '-'
                overall_remark = 'Incomplete'
            elif overall_pass:
                overall_grade = s_res['overall_grade']
                overall_remark = s_res['overall_remark']
            else:
                overall_grade = 'F'
                overall_remark = 'Fail'

            if overall_pass:
                passed_count += 1
            else:
                failed_count += 1

            if overall_grade in grade_counts:
                grade_counts[overall_grade] += 1
            else:
                grade_counts['F'] += 1

            all_gpas.append(float(gpa) if gpa is not None else 0.0)
            if student_total > highest_score:
                highest_score = student_total

            raw_student_data.append({
                'enrollment': enr,
                'student': student,
                'section_name': enr.section.name if enr.section else '-',
                'group': enr.group or '-',
                'total_obtained': student_total,
                'percentage': pct,
                'gpa': gpa,
                'overall_grade': overall_grade,
                'overall_remark': overall_remark,
                'is_passed': overall_pass,
                'is_incomplete': is_incomplete,
                'failed_subjects': failed_subjects,
                'failed_count': len(failed_subjects),
                'failed_code': f"F{len(failed_subjects)}" if failed_subjects else ('Inc' if is_incomplete else '-'),
                'bangla_1st_marks': float(s_res.get('bangla_1st_marks', 0.0)),
            })

        # Calculate merit ranks: passed and complete students ranked by GPA desc, then total desc, then Bangla 1st desc, then roll asc
        passed_rows = [r for r in raw_student_data if r['is_passed'] and not r['is_incomplete']]
        passed_rows.sort(key=passing_student_merit_key)
        for rank_idx, r in enumerate(passed_rows, start=1):
            r['rank'] = rank_idx
            r['merit_serial'] = rank_idx

        # Failed rows ranked by fewer failing subjects, then total desc, then Bangla 1st desc, then roll asc
        failed_rows = [r for r in raw_student_data if not r['is_passed'] or r['is_incomplete']]
        failed_rows.sort(key=failing_student_merit_key)
        for f_idx, r in enumerate(failed_rows, start=1):
            r['rank'] = '-'
            r['merit_serial'] = len(passed_rows) + f_idx
            r['failing_serial'] = f_idx

        # Combine: passed first, then failed
        combined_rows = passed_rows + failed_rows

        # Filter by status if requested
        if selected_status == 'passed':
            student_rows = passed_rows
        elif selected_status == 'failed':
            student_rows = failed_rows
        else:
            student_rows = combined_rows

        total_students = len(enrollments)
        pass_rate = round((passed_count / total_students * 100), 1) if total_students > 0 else 0.0
        avg_gpa = round(sum(float(x) for x in all_gpas) / len(all_gpas), 2) if all_gpas else 0.00

        stats = {
            'total_students': total_students,
            'passed_count': passed_count,
            'failed_count': failed_count,
            'pass_rate': pass_rate,
            'avg_gpa': avg_gpa,
            'total_full_marks': total_class_full,
            'highest_score': math.ceil(float(highest_score)),
            'grade_distribution': [{'grade': k, 'count': grade_counts.get(k, 0)} for k in ['A+', 'A', 'A-', 'B', 'C', 'D', 'F']],
        }

    from academics.utils import get_class_sections_map
    sections_by_class_json = json.dumps(get_class_sections_map(school))

    context = {
        'form': form,
        'exam': exam,
        'class_level': class_level,
        'section': section,
        'group': selected_group,
        'status': selected_status,
        'student_rows': student_rows,
        'stats': stats,
        'sections_by_class_json': sections_by_class_json,
    }
    return render(request, 'examinations/result_sheet.html', context)


@login_required
def export_result_sheet_csv(request):
    """Exports official merit list / result sheet as CSV"""
    exam_id = request.GET.get('exam')
    class_id = request.GET.get('class_level')
    section_id = request.GET.get('section')
    group = request.GET.get('group', '').strip()
    status_filter = request.GET.get('status', '').strip()

    if not (exam_id and class_id):
        messages.error(request, "Please select an Exam and Class to export the result sheet.")
        return redirect('result_sheet')

    exam = get_object_or_404(Exam, id=exam_id)
    class_level = get_object_or_404(ClassLevel, id=class_id)
    section = Section.objects.filter(id=section_id).first() if section_id else None

    exam_subjects = ensure_exam_subjects_for_class(exam, class_level)

    enrollment_filter = {
        'session': exam.session,
        'class_level': class_level,
    }
    if section:
        enrollment_filter['section'] = section
    if group:
        enrollment_filter['group'] = group

    enrollments = list(StudentEnrollment.objects.filter(
        **enrollment_filter
    ).select_related('student', 'section').order_by('roll_number'))

    marks = list(StudentMark.objects.filter(
        exam_subject__in=exam_subjects,
        student__in=[e.student for e in enrollments]
    ).select_related('exam_subject__subject', 'exam_subject__class_level', 'student'))

    link_combined_marks(marks, class_level)
    marks_map = {(m.student_id, m.exam_subject_id): m for m in marks}
    total_class_full = sum(es.full_marks for es in exam_subjects)

    sec_name = f"_{section.name}" if section else "_AllSections"
    response = HttpResponse(content_type='text/csv')
    safe_name = f"result_sheet_{class_level.name}{sec_name}_{exam.name}".replace(' ', '_')
    response['Content-Disposition'] = f'attachment; filename="{safe_name}.csv"'

    writer = csv.writer(response)
    writer.writerow(['Merit Rank', 'Roll', 'Student Name', 'Admission No', 'Class', 'Section', 'Group', 'Total Marks', 'Percentage', 'GPA', 'Total Grade', 'Result Status', 'Failed Subjects'])

    records = []
    for enr in enrollments:
        st = enr.student
        student_total = Decimal('0.00')
        student_mark_objs = []
        is_student_passed = True
        failed_subjects = []
        student_applicable_subjects = [es for es in exam_subjects if is_student_applicable_for_subject(enr, es.subject, class_level=class_level)]
        student_total_full = sum(es.full_marks for es in student_applicable_subjects)

        for es in student_applicable_subjects:
            mark_obj = marks_map.get((st.id, es.id))
            if mark_obj:
                student_mark_objs.append(mark_obj)
                if mark_obj.is_absent:
                    is_student_passed = False
                    failed_subjects.append(f"{es.subject.name} (Absent)")
                else:
                    student_total += mark_obj.marks_obtained
                    if not mark_obj.is_passed:
                        is_student_passed = False
                        failed_subjects.append(f"{es.subject.name}")
            else:
                is_student_passed = False
                failed_subjects.append(f"{es.subject.name} (No marks)")

        s_res = calculate_student_exam_result(st, student_mark_objs, class_level)
        pct = round((float(student_total) / float(student_total_full) * 100), 2) if student_total_full > 0 else 0.0
        gpa = float(s_res['gpa']) if s_res['gpa'] is not None else 0.00
        overall_pass = s_res['all_passed'] and is_student_passed and bool(student_applicable_subjects)
        is_incomplete = s_res['is_incomplete']
        if is_incomplete:
            overall_grade = '-'
        elif overall_pass:
            overall_grade = s_res['overall_grade']
        else:
            overall_grade = 'F'

        records.append({
            'roll': enr.roll_number,
            'name': st.full_name,
            'admission_no': st.admission_number,
            'class_name': class_level.name,
            'section_name': enr.section.name if enr.section else '-',
            'group': enr.group or '-',
            'total': student_total,
            'pct': pct,
            'gpa': gpa,
            'grade': overall_grade,
            'is_passed': overall_pass,
            'is_incomplete': is_incomplete,
            'failed_str': f"F{len(failed_subjects)}" if failed_subjects else "-",
            'failed_count': len(failed_subjects),
            'bangla_1st_marks': float(s_res.get('bangla_1st_marks', 0.0)),
        })

    passed_recs = [r for r in records if r['is_passed'] and not r['is_incomplete']]
    passed_recs.sort(key=passing_student_merit_key)
    for idx, r in enumerate(passed_recs, start=1):
        r['rank'] = idx

    failed_recs = [r for r in records if not r['is_passed'] or r['is_incomplete']]
    failed_recs.sort(key=failing_student_merit_key)
    for r in failed_recs:
        r['rank'] = '-'

    all_sorted = passed_recs + failed_recs
    if status_filter == 'passed':
        final_list = passed_recs
    elif status_filter == 'failed':
        final_list = failed_recs
    else:
        final_list = all_sorted

    for r in final_list:
        writer.writerow([
            r['rank'],
            r['roll'],
            r['name'],
            r['admission_no'],
            r['class_name'],
            r['section_name'],
            r['group'],
            f"{r['total']:g}",
            f"{r['pct']}%",
            f"{r['gpa']:.2f}",
            r['grade'],
            'PASSED' if r['is_passed'] else 'FAILED',
            r['failed_str'],
        ])

    return response


@login_required
def batch_dual_report_cards(request, exam1_id, exam2_id, class_level_id):
    """
    Batch Dual Marksheets View:
    Renders all student dual-examination comparison marksheets for a class/section sequentially
    on single-page A4 landscape cards with page breaks, allowing one-click browser batch printing.
    """
    if getattr(request.user, 'is_student', False):
        messages.error(request, "Students cannot access batch report cards.")
        return redirect('student_portal')

    exam1 = get_object_or_404(Exam, id=exam1_id)
    exam2 = get_object_or_404(Exam, id=exam2_id)
    class_level = get_object_or_404(ClassLevel, id=class_level_id)

    section_id = request.GET.get('section')
    section = None
    if section_id:
        section = get_object_or_404(Section, id=section_id)

    target_session = exam1.session or exam2.session or AcademicSession.objects.filter(is_current=True).first()

    filter_kwargs = {
        'session': target_session,
        'class_level': class_level,
    }
    if section:
        filter_kwargs['section'] = section

    enrollments = list(StudentEnrollment.objects.filter(
        **filter_kwargs
    ).select_related('student', 'section', 'session', 'class_level').order_by('roll_number'))

    from django.db.models import Max, Avg
    def get_exam_stats(exam_obj):
        stats_qs = StudentMark.objects.filter(
            exam_subject__exam=exam_obj,
            exam_subject__class_level=class_level,
            is_absent=False
        ).values('exam_subject__subject_id').annotate(
            highest=Max('marks_obtained'),
            avg=Avg('marks_obtained')
        )
        return {
            item['exam_subject__subject_id']: {
                'highest': item['highest'],
                'avg': round(item['avg'], 1) if item['avg'] is not None else None
            }
            for item in stats_qs
        }

    stats1 = get_exam_stats(exam1)
    stats2 = get_exam_stats(exam2)

    def precompute_rankings(exam_obj):
        all_enr = list(StudentEnrollment.objects.filter(session=exam_obj.session, class_level=class_level).select_related('student'))
        all_marks = list(StudentMark.objects.filter(exam_subject__exam=exam_obj, student__in=[e.student for e in all_enr]).select_related('exam_subject__subject', 'exam_subject__class_level'))
        link_combined_marks(all_marks, class_level)
        m_by_st = {}
        for m in all_marks:
            m_by_st.setdefault(m.student_id, []).append(m)

        rank_list = []
        for e in all_enr:
            st_m = m_by_st.get(e.student_id, [])
            r = calculate_student_exam_result(e.student, st_m, class_level)
            tot = sum(m.marks_obtained for m in st_m if not m.is_absent and not getattr(m, 'is_unmarked', False))
            b1_marks = float(r.get('bangla_1st_marks', 0.0))
            rank_list.append({
                'student_id': e.student_id,
                'section_id': e.section_id,
                'is_passed': r['all_passed'] and not r['is_incomplete'],
                'gpa': float(r['gpa'] or 0.00),
                'total': float(tot),
                'bangla_1st_marks': b1_marks,
                'roll_number': e.roll_number,
            })
        passed_ranks = [x for x in rank_list if x['is_passed']]
        passed_ranks.sort(key=passing_student_merit_key)
        c_ranks = {item['student_id']: idx for idx, item in enumerate(passed_ranks, start=1)}
        s_ranks = {}
        for s_id in set(x['section_id'] for x in passed_ranks):
            sec_items = [x for x in passed_ranks if x['section_id'] == s_id]
            for idx, item in enumerate(sec_items, start=1):
                s_ranks[item['student_id']] = idx
        return c_ranks, s_ranks

    c_ranks1, s_ranks1 = precompute_rankings(exam1)
    c_ranks2, s_ranks2 = precompute_rankings(exam2)

    student_cards = []
    for enr in enrollments:
        st = enr.student

        def build_card_sheet(exam_obj, stats_map, c_ranks, s_ranks):
            marks = get_student_marksheet_marks(st, exam_obj, class_level=class_level)
            for m in marks:
                s_stat = stats_map.get(m.exam_subject.subject_id)
                m.class_highest = s_stat['highest'] if s_stat else None
                m.class_avg = s_stat['avg'] if s_stat else None

            tot_obt = sum(m.marks_obtained for m in marks if not m.is_absent and not getattr(m, 'is_unmarked', False))
            tot_full = sum(m.exam_subject.full_marks for m in marks)
            tot_pass = sum(m.exam_subject.pass_marks for m in marks)

            tot_cq_obt = sum(m.cq_marks or Decimal('0.00') for m in marks if not m.is_absent and not getattr(m, 'is_unmarked', False) and m.exam_subject.has_cq)
            tot_mcq_obt = sum(m.mcq_marks or Decimal('0.00') for m in marks if not m.is_absent and not getattr(m, 'is_unmarked', False) and m.exam_subject.has_mcq)
            tot_prac_obt = sum(m.practical_marks or Decimal('0.00') for m in marks if not m.is_absent and not getattr(m, 'is_unmarked', False) and m.exam_subject.has_practical)

            tot_cq_full = sum(m.exam_subject.cq_full_marks for m in marks if m.exam_subject.has_cq)
            tot_mcq_full = sum(m.exam_subject.mcq_full_marks for m in marks if m.exam_subject.has_mcq)
            tot_prac_full = sum(m.exam_subject.practical_full_marks for m in marks if m.exam_subject.has_practical)

            overall_pct = round((float(tot_obt) / float(tot_full) * 100), 2) if tot_full > 0 else 0.00
            res = calculate_student_exam_result(st, marks, class_level)

            return {
                'exam': exam_obj,
                'marks': marks,
                'total_obtained': tot_obt,
                'total_full': tot_full,
                'total_pass': tot_pass,
                'total_cq_obtained': tot_cq_obt,
                'total_mcq_obtained': tot_mcq_obt,
                'total_practical_obtained': tot_prac_obt,
                'total_cq_full': tot_cq_full,
                'total_mcq_full': tot_mcq_full,
                'total_practical_full': tot_prac_full,
                'has_any_cq': any(m.exam_subject.has_cq for m in marks),
                'has_any_mcq': any(m.exam_subject.has_mcq for m in marks),
                'has_any_practical': any(m.exam_subject.has_practical for m in marks),
                'overall_percentage': overall_pct,
                'all_passed': res['all_passed'],
                'is_incomplete': res['is_incomplete'],
                'failed_subjects': res['failed_subjects'],
                'optional_bonus': res['optional_bonus'],
                'gpa': float(res['gpa']) if res['gpa'] is not None else None,
                'overall_grade': res['overall_grade'],
                'overall_remark': res['overall_remark'],
                'section_rank': s_ranks.get(st.id, '-'),
                'class_rank': c_ranks.get(st.id, '-'),
            }

        ms1 = build_card_sheet(exam1, stats1, c_ranks1, s_ranks1)
        ms2 = build_card_sheet(exam2, stats2, c_ranks2, s_ranks2)

        m1_by_sub = {m.exam_subject.subject_id: m for m in ms1['marks']}
        for m2 in ms2['marks']:
            m1 = m1_by_sub.get(m2.exam_subject.subject_id)
            if m1 and not m1.is_absent and not m2.is_absent and not getattr(m1, 'is_unmarked', False) and not getattr(m2, 'is_unmarked', False):
                m2.subject_marks_diff = round(m2.marks_obtained - m1.marks_obtained, 1)
            else:
                m2.subject_marks_diff = None

        gpa_diff = None
        marks_diff = None
        if ms1['gpa'] is not None and ms2['gpa'] is not None:
            gpa_diff = round(ms2['gpa'] - ms1['gpa'], 2)
            marks_diff = round(ms2['total_obtained'] - ms1['total_obtained'], 2)

        student_cards.append({
            'student': st,
            'enrollment': enr,
            'marksheet1': ms1,
            'marksheet2': ms2,
            'gpa_diff': gpa_diff,
            'marks_diff': marks_diff,
        })

    school = SchoolSetting.objects.first()
    all_sections = Section.objects.filter(class_level=class_level).order_by('name')

    context = {
        'exam1': exam1,
        'exam2': exam2,
        'class_level': class_level,
        'section': section,
        'all_sections': all_sections,
        'student_cards': student_cards,
        'school': school,
        'total_students': len(student_cards),
    }
    return render(request, 'examinations/batch_dual_report_cards.html', context)


def compute_promotion_evaluation(exam1, exam2, class_level, section=None, w1=Decimal('50'), w2=Decimal('50')):
    """
    Evaluates students across two examinations with weights w1 and w2 to compute:
    Cumulative Weighted Marks, Cumulative GPA, Final Letter Grade, and Promotion Decision (PROMOTED / CONDITIONAL / RETAINED).
    """
    total_w = w1 + w2
    if total_w <= 0:
        w1, w2, total_w = Decimal('50'), Decimal('50'), Decimal('100')

    target_session = exam1.session or exam2.session or AcademicSession.objects.filter(is_current=True).first()
    filter_kwargs = {
        'session': target_session,
        'class_level': class_level,
    }
    if section:
        filter_kwargs['section'] = section

    enrollments = list(StudentEnrollment.objects.filter(
        **filter_kwargs
    ).select_related('student', 'section', 'session', 'class_level').order_by('roll_number'))

    all_m1 = list(StudentMark.objects.filter(exam_subject__exam=exam1, exam_subject__class_level=class_level).select_related('exam_subject__subject'))
    all_m2 = list(StudentMark.objects.filter(exam_subject__exam=exam2, exam_subject__class_level=class_level).select_related('exam_subject__subject'))

    m1_map = {}
    for m in all_m1:
        m1_map.setdefault(m.student_id, {})[m.exam_subject.subject_id] = m

    m2_map = {}
    for m in all_m2:
        m2_map.setdefault(m.student_id, {})[m.exam_subject.subject_id] = m

    grade_scales = list(GradeScale.objects.all().order_by('-min_score'))
    def get_subject_grade_point(percentage):
        for s in grade_scales:
            if percentage >= float(s.min_score):
                return float(s.grade_point), s.grade_name
        return 0.0, 'F'

    student_records = []
    for enr in enrollments:
        st = enr.student
        st_m1 = m1_map.get(st.id, {})
        st_m2 = m2_map.get(st.id, {})

        r1 = calculate_student_exam_result(st, list(st_m1.values()), class_level)
        r2 = calculate_student_exam_result(st, list(st_m2.values()), class_level)
        term1_gpa = float(r1['gpa']) if r1['gpa'] is not None else None
        term2_gpa = float(r2['gpa']) if r2['gpa'] is not None else None

        offered = class_level.offered_subjects.all().order_by('name')
        if not offered.exists():
            offered = Subject.objects.all().order_by('name')

        subject_results = []
        cum_total = Decimal('0.00')
        cum_full = Decimal('0.00')
        failed_count = 0
        failed_subject_names = []

        is_junior = is_junior_class(class_level)

        for subj in offered:
            if not is_student_applicable_for_subject(enr, subj, class_level=class_level):
                continue

            sub_m1 = st_m1.get(subj.id)
            sub_m2 = st_m2.get(subj.id)

            m1_score = sub_m1.marks_obtained if sub_m1 and not sub_m1.is_absent else Decimal('0.00')
            m2_score = sub_m2.marks_obtained if sub_m2 and not sub_m2.is_absent else Decimal('0.00')
            full_m = subj.full_marks or Decimal('100.00')
            pass_m = subj.pass_marks or Decimal('33.00')

            weighted_score = round((m1_score * w1 + m2_score * w2) / total_w, 1)
            pct = round((float(weighted_score) / float(full_m) * 100), 2) if full_m > 0 else 0.00
            gp, l_grade = get_subject_grade_point(pct)

            is_sub_passed = (weighted_score >= pass_m) and (l_grade != 'F')
            if not is_sub_passed:
                failed_count += 1
                failed_subject_names.append(subj.name)

            cum_total += weighted_score
            cum_full += full_m

            subject_results.append({
                'subject': subj,
                'm1_score': m1_score,
                'm2_score': m2_score,
                'weighted_score': weighted_score,
                'full_marks': full_m,
                'grade': l_grade,
                'grade_point': gp,
                'is_passed': is_sub_passed,
                'is_optional': subj.is_optional and not is_junior,
            })

        compulsory_gps = []
        optional_gp = None
        for sr in subject_results:
            if sr['is_optional']:
                optional_gp = sr['grade_point']
            else:
                compulsory_gps.append(sr['grade_point'])

        if compulsory_gps:
            base_gp_sum = sum(compulsory_gps)
            optional_bonus = max(0.0, optional_gp - 2.0) if (optional_gp is not None and not is_junior) else 0.0
            cum_gpa = round(min(5.00, (base_gp_sum + optional_bonus) / len(compulsory_gps)), 2)
        else:
            cum_gpa = 0.00

        if cum_gpa >= 5.00:
            final_grade = 'A+'
        elif cum_gpa >= 4.00:
            final_grade = 'A'
        elif cum_gpa >= 3.50:
            final_grade = 'A-'
        elif cum_gpa >= 3.00:
            final_grade = 'B'
        elif cum_gpa >= 2.00:
            final_grade = 'C'
        elif cum_gpa >= 1.00:
            final_grade = 'D'
        else:
            final_grade = 'F'

        if failed_count > 0:
            final_grade = 'F'

        if failed_count == 0 and cum_gpa >= 1.00:
            promotion_status = 'PROMOTED'
            status_label = 'Promoted'
            badge_class = 'bg-success'
        elif failed_count in [1, 2]:
            promotion_status = 'CONDITIONAL'
            status_label = f'Promoted (Conditional: {failed_count} Subj)'
            badge_class = 'bg-warning text-dark'
        else:
            promotion_status = 'RETAINED'
            status_label = f'Retained ({failed_count} Failed)'
            badge_class = 'bg-danger'

        b1_marks = 0.0
        for sr in subject_results:
            subj = sr['subject']
            if get_combined_subject_type(getattr(subj, 'code', ''), getattr(subj, 'name', '')) == ('BANGLA', 1):
                b1_marks = float(sr['weighted_score'])
                break

        student_records.append({
            'student': st,
            'enrollment': enr,
            'roll': enr.roll_number,
            'section_id': enr.section_id,
            'section_name': enr.section.name if enr.section else '-',
            'group': enr.group or '-',
            'term1_gpa': term1_gpa,
            'term2_gpa': term2_gpa,
            'cumulative_total': float(cum_total),
            'cumulative_full': float(cum_full),
            'cumulative_percentage': round(float(cum_total) / float(cum_full) * 100, 1) if cum_full > 0 else 0.0,
            'cumulative_gpa': cum_gpa if failed_count == 0 else 0.00,
            'actual_gpa': cum_gpa,
            'final_grade': final_grade,
            'failed_count': failed_count,
            'failed_subjects': failed_subject_names,
            'status': promotion_status,
            'status_label': status_label,
            'badge_class': badge_class,
            'bangla_1st_marks': b1_marks,
        })

    # Sort passing students by (-GPA, -Total, -Bangla 1st, Roll)
    passed_students = [r for r in student_records if r['status'] == 'PROMOTED']
    passed_students.sort(key=lambda x: (-x['cumulative_gpa'], -x['cumulative_total'], -x.get('bangla_1st_marks', 0.0), x['roll']))
    for idx, r in enumerate(passed_students, start=1):
        r['merit_rank'] = idx
        r['merit_serial'] = idx

    # Sort failing students by (Fewer failed subjects, -Total, -Bangla 1st, Roll)
    failing_students = [r for r in student_records if r['status'] != 'PROMOTED']
    failing_students.sort(key=lambda x: (x['failed_count'], -x['cumulative_total'], -x.get('bangla_1st_marks', 0.0), x['roll']))
    for f_idx, r in enumerate(failing_students, start=1):
        r['merit_rank'] = '-'
        r['merit_serial'] = len(passed_students) + f_idx
        r['failing_serial'] = f_idx

    student_records = passed_students + failing_students
    return student_records


@login_required
@teacher_required
def annual_promotion_sheet(request):
    """
    Annual Promotion & Cumulative Result Sheet:
    Combines two examination assessments (e.g. Term 1 & Term 2) with customizable weights
    to calculate Cumulative GPA, final NCTB grades, and end-of-year promotion decisions.
    """
    if getattr(request.user, 'is_student', False):
        messages.error(request, "Students cannot access promotion sheets.")
        return redirect('student_portal')

    classes = ClassLevel.objects.all().order_by('numeric_order')
    active_session = AcademicSession.objects.filter(is_current=True).first()
    exams = Exam.objects.all().order_by('-start_date')
    if active_session:
        session_exams = Exam.objects.filter(session=active_session).order_by('start_date')
    else:
        session_exams = exams

    class_id = request.GET.get('class_level')
    section_id = request.GET.get('section')
    exam1_id = request.GET.get('exam1')
    exam2_id = request.GET.get('exam2')
    weight_ratio = request.GET.get('weight_ratio', '50-50')
    status_filter = request.GET.get('status', '').strip().upper()

    selected_class = None
    if class_id:
        selected_class = ClassLevel.objects.filter(id=class_id).first()
    if not selected_class and classes.exists():
        selected_class = classes.first()

    selected_section = None
    if section_id and selected_class:
        selected_section = Section.objects.filter(id=section_id, class_level=selected_class).first()

    selected_exam1 = None
    selected_exam2 = None
    if exam1_id:
        selected_exam1 = Exam.objects.filter(id=exam1_id).first()
    if exam2_id:
        selected_exam2 = Exam.objects.filter(id=exam2_id).first()

    available_exams = list(session_exams) if session_exams.exists() else list(exams)
    if not selected_exam1 and available_exams:
        selected_exam1 = available_exams[0]
    if not selected_exam2 and len(available_exams) > 1:
        selected_exam2 = available_exams[1]
    elif not selected_exam2 and available_exams:
        selected_exam2 = available_exams[0]

    if weight_ratio == '40-60':
        w1, w2 = Decimal('40'), Decimal('60')
    elif weight_ratio == '30-70':
        w1, w2 = Decimal('30'), Decimal('70')
    else:
        weight_ratio = '50-50'
        w1, w2 = Decimal('50'), Decimal('50')

    records = []
    promoted_count = 0
    conditional_count = 0
    retained_count = 0
    promoted_pct = 0.0

    if selected_class and selected_exam1 and selected_exam2:
        all_records = compute_promotion_evaluation(
            selected_exam1, selected_exam2, selected_class,
            section=selected_section, w1=w1, w2=w2
        )
        promoted_count = sum(1 for r in all_records if r['status'] == 'PROMOTED')
        conditional_count = sum(1 for r in all_records if r['status'] == 'CONDITIONAL')
        retained_count = sum(1 for r in all_records if r['status'] == 'RETAINED')
        total_eval = len(all_records)
        promoted_pct = round((promoted_count / total_eval * 100), 1) if total_eval > 0 else 0.0

        if status_filter in ['PROMOTED', 'CONDITIONAL', 'RETAINED']:
            records = [r for r in all_records if r['status'] == status_filter]
        else:
            records = all_records

    sections = Section.objects.filter(class_level=selected_class).order_by('name') if selected_class else []
    school = SchoolSetting.objects.first()

    context = {
        'classes': classes,
        'sections': sections,
        'exams': exams,
        'available_exams': available_exams,
        'selected_class': selected_class,
        'selected_section': selected_section,
        'selected_exam1': selected_exam1,
        'selected_exam2': selected_exam2,
        'weight_ratio': weight_ratio,
        'status_filter': status_filter,
        'records': records,
        'total_evaluated': len(records),
        'promoted_count': promoted_count,
        'conditional_count': conditional_count,
        'retained_count': retained_count,
        'promoted_pct': promoted_pct,
        'school': school,
    }
    return render(request, 'examinations/annual_promotion_sheet.html', context)


@login_required
def export_promotion_sheet_csv(request):
    """
    Export Annual Cumulative Promotion Sheet as CSV.
    """
    if getattr(request.user, 'is_student', False):
        return HttpResponseForbidden("Access Denied")

    class_id = request.GET.get('class_level')
    section_id = request.GET.get('section')
    exam1_id = request.GET.get('exam1')
    exam2_id = request.GET.get('exam2')
    weight_ratio = request.GET.get('weight_ratio', '50-50')
    status_filter = request.GET.get('status', '').strip().upper()

    exam1 = get_object_or_404(Exam, id=exam1_id)
    exam2 = get_object_or_404(Exam, id=exam2_id)
    class_level = get_object_or_404(ClassLevel, id=class_id)
    section = Section.objects.filter(id=section_id, class_level=class_level).first() if section_id else None

    if weight_ratio == '40-60':
        w1, w2 = Decimal('40'), Decimal('60')
    elif weight_ratio == '30-70':
        w1, w2 = Decimal('30'), Decimal('70')
    else:
        weight_ratio = '50-50'
        w1, w2 = Decimal('50'), Decimal('50')

    all_records = compute_promotion_evaluation(
        exam1, exam2, class_level,
        section=section, w1=w1, w2=w2
    )

    if status_filter in ['PROMOTED', 'CONDITIONAL', 'RETAINED']:
        records = [r for r in all_records if r['status'] == status_filter]
    else:
        records = all_records

    safe_title = f"Promotion_Sheet_{class_level.name}_{exam1.name}_vs_{exam2.name}".replace(' ', '_')
    response = HttpResponse(content_type='text/csv; charset=utf-8')
    response['Content-Disposition'] = f'attachment; filename="{safe_title}.csv"'
    response.write('\ufeff')

    writer = csv.writer(response)
    writer.writerow([
        "Merit Rank", "Roll No", "Student Name", "Admission No", "Class", "Section", "Group",
        f"Term 1 GPA ({exam1.name})", f"Term 2 GPA ({exam2.name})",
        "Weighted Total Marks", "Cumulative GPA", "Final Grade", "Promotion Decision", "Failed Subjects"
    ])

    for r in records:
        writer.writerow([
            r['merit_rank'],
            r['roll'],
            r['student'].full_name,
            r['student'].admission_number,
            class_level.name,
            r['section_name'],
            r['group'],
            f"{r['term1_gpa']:.2f}" if r['term1_gpa'] is not None else "-",
            f"{r['term2_gpa']:.2f}" if r['term2_gpa'] is not None else "-",
            f"{r['cumulative_total']:g}",
            f"{r['cumulative_gpa']:.2f}",
            r['final_grade'],
            r['status_label'],
            ", ".join(r['failed_subjects']) if r['failed_subjects'] else "None",
        ])

    return response




