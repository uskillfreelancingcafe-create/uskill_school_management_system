import csv
import io
import json
import re
import time
import base64
import zipfile
from datetime import datetime, date
from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.db import transaction
from django.http import HttpResponse, JsonResponse
from django.urls import reverse
from django.core.files.base import ContentFile
from .models import Student, StudentEnrollment
from .forms import StudentAdmissionForm, StudentEditForm
from academics.models import ClassLevel, ClassPeriod, TimetableEntry, Section
from core.models import AcademicSession, SchoolSetting, Notice, get_tenant_school_filter
from accounts.models import User
from accounts.decorators import teacher_required, admin_required
from .account_services import create_or_link_student_account, bulk_create_student_accounts, clean_student_username
from .id_card_generator import generate_single_id_card_pdf, generate_bulk_id_cards_pdf, get_student_qr_svg
from .utils import (
    generate_next_admission_number,
    save_repositioned_student_photo,
    process_repositioned_image,
    get_student_navigation,
    get_fourth_subjects_payload,
    is_senior_group_class,
    resolve_fourth_subject,
)
from examinations.models import StudentMark
from finance.models import FeeInvoice

@login_required
def student_list(request):
    school = getattr(request, 'school', None)
    query = request.GET.get('q', '')
    class_filter = request.GET.get('class_level', '')
    session_filter = request.GET.get('session', '')
    privilege_filter = request.GET.get('privilege', '')

    sessions = AcademicSession.objects.filter(get_tenant_school_filter(school)).order_by('-start_date')
    current_session = AcademicSession.objects.filter(get_tenant_school_filter(school), is_current=True).first()

    selected_session = None
    if session_filter and session_filter.isdigit():
        selected_session = AcademicSession.objects.filter(get_tenant_school_filter(school), id=int(session_filter)).first()
    elif not session_filter and current_session:
        selected_session = current_session

    enrollments = StudentEnrollment.objects.filter(get_tenant_school_filter(school, prefix='student__')).select_related('student', 'class_level', 'section', 'session')

    if selected_session:
        enrollments = enrollments.filter(session=selected_session)

    selected_class_id = None
    if class_filter and class_filter.isdigit():
        selected_class_id = int(class_filter)
        enrollments = enrollments.filter(class_level_id=selected_class_id)

    if query:
        enrollments = enrollments.filter(
            student__first_name__icontains=query
        ) | enrollments.filter(
            student__last_name__icontains=query
        ) | enrollments.filter(
            student__admission_number__icontains=query
        )

    if privilege_filter:
        enrollments = enrollments.filter(student__privilege=privilege_filter)

    classes = ClassLevel.objects.filter(get_tenant_school_filter(school)).order_by('numeric_order')
    for cl in classes:
        cl.is_selected = (cl.id == selected_class_id)
        cl.student_count = cl.enrolled_students.filter(get_tenant_school_filter(school, prefix='student__'), session=selected_session).count() if selected_session else cl.enrolled_students.filter(get_tenant_school_filter(school, prefix='student__')).count()

    base_count_qs = StudentEnrollment.objects.filter(get_tenant_school_filter(school, prefix='student__'))
    total_students_count = base_count_qs.filter(session=selected_session).count() if selected_session else base_count_qs.count()

    context = {
        'enrollments': enrollments,
        'classes': classes,
        'sessions': sessions,
        'selected_session': selected_session,
        'current_session': current_session,
        'query': query,
        'class_filter': class_filter,
        'privilege_filter': privilege_filter,
        'privileges': Student.PRIVILEGE_CHOICES,
        'total_students_count': total_students_count,
    }
    return render(request, 'students/student_list.html', context)


@login_required
def student_admission(request):
    school = getattr(request, 'school', None)
    if request.method == 'POST':
        form = StudentAdmissionForm(request.POST, request.FILES, school=school)
        if form.is_valid():
            try:
                with transaction.atomic():
                    # 1. Save Student profile
                    student = form.save(commit=False)
                    if school and not student.school_id:
                        student.school = school
                    student.save()

                    # Handle repositioned photo if supplied via client crop modal
                    repo_b64 = request.POST.get('repositioned_photo_base64')
                    if repo_b64 and repo_b64.strip():
                        try:
                            save_repositioned_student_photo(student, base64_str=repo_b64.strip())
                        except Exception:
                            pass

                    # 2. Save Enrollment record
                    StudentEnrollment.objects.create(
                        student=student,
                        session=form.cleaned_data['session'],
                        class_level=form.cleaned_data['class_level'],
                        section=form.cleaned_data['section'],
                        roll_number=form.cleaned_data['roll_number'],
                        group=form.cleaned_data.get('group') or None,
                        fourth_subject=form.cleaned_data.get('fourth_subject') or None,
                    )

                    # 3. Automatically generate portal login account
                    create_or_link_student_account(student)

                messages.success(request, f"Student {student.full_name} admitted successfully!")
                return redirect('student_detail', student_id=student.id)
            except Exception as e:
                messages.error(request, f"Error saving enrollment: {str(e)}")
    else:
        form = StudentAdmissionForm(school=school)

    from academics.utils import get_class_sections_map
    return render(request, 'students/student_admission.html', {
        'form': form,
        'class_sections_json': json.dumps(get_class_sections_map(school)),
        'fourth_subjects_json': json.dumps(get_fourth_subjects_payload(school)),
    })


@login_required
def student_detail(request, student_id):
    school = getattr(request, 'school', None)
    student = get_object_or_404(Student.objects.filter(get_tenant_school_filter(school)), id=student_id)
    enrollments = student.enrollments.select_related('session', 'class_level', 'section', 'fourth_subject').order_by('-session__start_date')

    # Latest enrollment (most recent academic year)
    latest_enrollment = enrollments.first()

    # Active academic session enrollment (if any)
    current_session = AcademicSession.objects.filter(get_tenant_school_filter(school), is_current=True).first()
    active_session_enrollment = enrollments.filter(session=current_session).first() if current_session else None

    # Primary enrollment to display: prefer active session if enrolled, otherwise latest
    current_enrollment = active_session_enrollment or latest_enrollment

    # Fee history
    invoices = student.invoices.all().order_by('-due_date')

    # Exam marks history grouped by Examination event
    marks = StudentMark.objects.filter(student=student).select_related(
        'exam_subject__exam', 'exam_subject__subject'
    ).order_by('exam_subject__exam__start_date', 'exam_subject__subject__name')

    exam_groups = {}
    for m in marks:
        exam = m.exam_subject.exam
        if exam not in exam_groups:
            exam_groups[exam] = []
        exam_groups[exam].append(m)

    exams_data = []
    for exam, exam_marks in exam_groups.items():
        total_obt = sum(m.marks_obtained for m in exam_marks if not m.is_absent)
        total_max = sum(m.exam_subject.full_marks for m in exam_marks)
        pct = round((float(total_obt) / float(total_max) * 100), 2) if total_max > 0 else 0.0
        all_pass = all(m.is_passed for m in exam_marks)
        exams_data.append({
            'exam': exam,
            'marks': exam_marks,
            'total_obtained': total_obt,
            'total_full': total_max,
            'percentage': pct,
            'all_passed': all_pass,
        })

    # Attendance history
    all_attendance = student.attendance_records.all()
    total_att = all_attendance.count()
    present_att = all_attendance.filter(status='PRESENT').count()
    attendance_rate = round((present_att / total_att * 100), 1) if total_att > 0 else 0.0
    attendance_records = all_attendance.order_by('-date')[:30]

    qr_svg = get_student_qr_svg(student.admission_number, size=110)

    # Annual Fee Assessment based on class fee structure and student privilege
    can_view_finance = bool(
        request.user.is_superuser
        or getattr(request.user, 'is_school_admin', False)
        or getattr(request.user, 'is_accountant', False)
    )
    if can_view_finance:
        from finance.services import calculate_student_annual_fee
        annual_fee_data = calculate_student_annual_fee(
            student, current_session or (latest_enrollment.session if latest_enrollment else None)
        )
    else:
        invoices = []
        annual_fee_data = None

    context = {
        'student': student,
        'enrollments': enrollments,
        'latest_enrollment': latest_enrollment,
        'active_session_enrollment': active_session_enrollment,
        'current_enrollment': current_enrollment,
        'can_view_finance': can_view_finance,
        'invoices': invoices,
        'annual_fee_data': annual_fee_data,
        'marks': marks,
        'exams_data': exams_data,
        'attendance_records': attendance_records,
        'attendance_rate': attendance_rate,
        'qr_svg': qr_svg,
    }
    return render(request, 'students/student_detail.html', context)


@login_required
def student_edit(request, student_id):
    school = getattr(request, 'school', None)
    student = get_object_or_404(Student.objects.filter(get_tenant_school_filter(school)), id=student_id)

    # Permission check: Admin or Teacher only
    if not (request.user.is_school_admin or request.user.is_teacher):
        messages.error(request, "You do not have permission to edit student records.")
        return redirect('student_detail', student_id=student.id)

    enrollments = student.enrollments.select_related('session', 'class_level', 'section', 'fourth_subject').order_by('-session__start_date')
    latest_enrollment = enrollments.first()
    current_session = AcademicSession.objects.filter(get_tenant_school_filter(school), is_current=True).first()
    active_session_enrollment = enrollments.filter(session=current_session).first() if current_session else None
    current_enrollment = active_session_enrollment or latest_enrollment

    sessions = AcademicSession.objects.filter(get_tenant_school_filter(school)).order_by('-start_date')
    classes = ClassLevel.objects.filter(get_tenant_school_filter(school)).prefetch_related('sections').order_by('numeric_order')

    class_sections_map = {}
    for cl in classes:
        class_sections_map[cl.id] = [
            {'id': s.id, 'name': s.name}
            for s in cl.sections.all()
        ]

    # Calculate student navigation (previous / next student within active class cohort)
    nav = get_student_navigation(student, current_enrollment, request)

    if request.method == 'POST':
        form = StudentEditForm(
            request.POST,
            request.FILES,
            instance=student,
            current_enrollment=current_enrollment,
            school=school
        )
        if form.is_valid():
            try:
                with transaction.atomic():
                    # Handle photo clear if requested
                    if request.POST.get('clear_photo') == '1' and student.photo:
                        student.photo.delete(save=False)
                        student.photo = None

                    updated_student = form.save()

                    # Handle repositioned photo if supplied via client crop modal
                    repo_b64 = request.POST.get('repositioned_photo_base64')
                    if repo_b64 and repo_b64.strip() and request.POST.get('clear_photo') != '1':
                        try:
                            save_repositioned_student_photo(updated_student, base64_str=repo_b64.strip())
                        except Exception:
                            pass

                save_action = request.POST.get('save_action', 'save')
                if save_action == 'save_and_next' and nav['next_student']:
                    messages.success(request, f"Saved changes for {updated_student.full_name}! Now editing {nav['next_student'].full_name}.")
                    return redirect(f"{reverse('student_edit', kwargs={'student_id': nav['next_student'].id})}{nav['query_params']}")
                elif save_action == 'save_and_prev' and nav['prev_student']:
                    messages.success(request, f"Saved changes for {updated_student.full_name}! Now editing {nav['prev_student'].full_name}.")
                    return redirect(f"{reverse('student_edit', kwargs={'student_id': nav['prev_student'].id})}{nav['query_params']}")
                else:
                    messages.success(request, f"Record for {updated_student.full_name} updated successfully!")
                    return redirect('student_detail', student_id=updated_student.id)
            except Exception as e:
                messages.error(request, f"Error updating student: {str(e)}")
        else:
            messages.error(request, "Please correct the errors indicated below.")
    else:
        form = StudentEditForm(
            instance=student,
            current_enrollment=current_enrollment,
            school=school
        )

    context = {
        'student': student,
        'form': form,
        'current_enrollment': current_enrollment,
        'enrollments': enrollments,
        'sessions': sessions,
        'classes': classes,
        'class_sections_json': json.dumps(class_sections_map),
        'fourth_subjects_json': json.dumps(get_fourth_subjects_payload(school)),
        'nav': nav,
        'prev_student': nav['prev_student'],
        'next_student': nav['next_student'],
    }
    return render(request, 'students/student_edit.html', context)


@login_required
def student_reposition_photo(request, student_id):
    """
    AJAX endpoint to update / reposition a student's photo.
    Accepts multipart/form-data (photo/image) or JSON/POST with base64 data.
    """
    student = get_object_or_404(Student, id=student_id)

    # Permission check: Admin, Teacher or Staff
    if not (request.user.is_school_admin or request.user.is_teacher or request.user.is_staff):
        return JsonResponse({'status': 'error', 'message': 'You do not have permission to modify student photos.'}, status=403)

    if request.method != 'POST':
        return JsonResponse({'status': 'error', 'message': 'Invalid request method. POST required.'}, status=405)

    photo_file = request.FILES.get('photo') or request.FILES.get('image')
    photo_b64 = request.POST.get('photo_base64') or request.POST.get('image_base64')

    if not photo_file and not photo_b64 and request.body:
        try:
            body_data = json.loads(request.body.decode('utf-8'))
            photo_b64 = body_data.get('photo_base64') or body_data.get('image_base64')
        except Exception:
            pass

    if not photo_file and not photo_b64:
        return JsonResponse({'status': 'error', 'message': 'No image file or base64 data received.'}, status=400)

    try:
        new_url = save_repositioned_student_photo(student, file_obj=photo_file, base64_str=photo_b64)
        return JsonResponse({
            'status': 'success',
            'message': f"Photo for {student.full_name} repositioned successfully!",
            'photo_url': new_url,
            'timestamp': int(time.time()),
        })
    except ValueError as ve:
        return JsonResponse({'status': 'error', 'message': str(ve)}, status=400)
    except Exception as e:
        return JsonResponse({'status': 'error', 'message': f"Failed to save repositioned photo: {str(e)}"}, status=500)




@login_required
def student_portal(request, slug=None):
    if slug:
        from core.models import School
        from core.middleware import set_current_school
        matched_school = School.objects.filter(slug__iexact=slug, is_active=True).first()
        if matched_school:
            request.school = matched_school
            set_current_school(matched_school)

    student = None
    is_preview = False
    all_students = []
    school = getattr(request, 'school', None)

    if hasattr(request.user, 'student_profile') and request.user.student_profile:
        student = request.user.student_profile
        if not school:
            school = student.school
    elif request.user.is_school_admin or request.user.is_teacher:
        is_preview = True
        all_students = Student.objects.filter(get_tenant_school_filter(school)).order_by('first_name', 'last_name')
        student_id = request.GET.get('student_id')
        if student_id:
            student = get_object_or_404(Student.objects.filter(get_tenant_school_filter(school)), id=student_id)
        else:
            student = all_students.first()

    if not student:
        messages.warning(request, "No student profile is linked to this account.")
        if getattr(request.user, 'is_student', False) or getattr(request.user, 'is_parent', False):
            return render(request, 'students/no_profile.html')
        return redirect('dashboard')

    if not school and getattr(student, 'school', None):
        school = student.school

    # Handle Student Self-Service Password Change
    if request.method == 'POST' and request.POST.get('action') == 'change_password':
        if not (hasattr(request.user, 'student_profile') and request.user.student_profile == student):
            messages.error(request, "You can only change the password for your own logged-in account.")
            return redirect('student_portal')

        current_p = request.POST.get('current_password', '')
        new_p = request.POST.get('new_password', '')
        confirm_p = request.POST.get('confirm_password', '')

        if not request.user.check_password(current_p):
            messages.error(request, "Current password is incorrect.")
        elif len(new_p) < 6:
            messages.error(request, "New password must be at least 6 characters long.")
        elif new_p != confirm_p:
            messages.error(request, "New passwords do not match.")
        else:
            from django.contrib.auth import update_session_auth_hash
            request.user.set_password(new_p)
            request.user.initial_password = None  # Erase initial password for privacy
            request.user.must_change_password = False
            request.user.save()
            update_session_auth_hash(request, request.user)
            messages.success(request, "Your account password has been updated successfully!")
        return redirect('student_portal')

    enrollments = student.enrollments.select_related('session', 'class_level', 'section')
    current_enrollment = enrollments.filter(session__is_current=True).first() or enrollments.first()

    from decimal import Decimal
    from finance.services import get_student_absence_fine_summary

    invoices = student.invoices.all().order_by('-due_date')
    total_invoiced = sum((Decimal(str(inv.total_amount)) for inv in invoices), Decimal('0.00'))
    total_paid = sum((Decimal(str(inv.total_paid)) for inv in invoices), Decimal('0.00'))
    unpaid_invoice_due = max(Decimal('0.00'), total_invoiced - total_paid)
    absence_summary = get_student_absence_fine_summary(student)
    unbilled_absence_fine = absence_summary['unbilled_absence_fine']
    total_due = unpaid_invoice_due + unbilled_absence_fine

    marks = StudentMark.objects.filter(student=student).select_related(
        'exam_subject__exam', 'exam_subject__subject'
    ).order_by('exam_subject__exam__start_date', 'exam_subject__subject__name')

    # Group marks by Examination so report cards and actions belong to the Exam as a whole
    exam_groups = {}
    for m in marks:
        exam = m.exam_subject.exam
        if exam not in exam_groups:
            exam_groups[exam] = []
        exam_groups[exam].append(m)

    exams_data = []
    for exam, exam_marks in exam_groups.items():
        total_obt = sum(m.marks_obtained for m in exam_marks if not m.is_absent)
        total_max = sum(m.exam_subject.full_marks for m in exam_marks)
        pct = round((float(total_obt) / float(total_max) * 100), 2) if total_max > 0 else 0.0
        all_pass = all(m.is_passed for m in exam_marks)
        exams_data.append({
            'exam': exam,
            'marks': exam_marks,
            'total_obtained': total_obt,
            'total_full': total_max,
            'percentage': pct,
            'all_passed': all_pass,
        })

    all_attendance = student.attendance_records.all()
    total_att = all_attendance.count()
    present_att = all_attendance.filter(status='PRESENT').count()
    attendance_rate = round((present_att / total_att * 100), 1) if total_att > 0 else 0.0
    attendance_records = all_attendance.order_by('-date')[:15]

    # Active notices for students and parents
    notices = Notice.objects.filter(get_tenant_school_filter(school), is_active=True).order_by('-is_pinned', '-published_date', '-id')[:15]

    # Class Timetable Matrix for this student's class and section
    timetable_matrix = []
    timetable_periods = ClassPeriod.objects.filter(get_tenant_school_filter(school)).order_by('period_number', 'start_time')
    timetable_periods = ClassPeriod.objects.all().order_by('period_number', 'start_time')
    if current_enrollment and timetable_periods.exists():
        entries = TimetableEntry.objects.filter(
            session=current_enrollment.session,
            class_level=current_enrollment.class_level,
            section=current_enrollment.section
        ).select_related('period', 'subject', 'teacher')
        entry_map = {(e.day_of_week, e.period_id): e for e in entries}

        days = [
            (1, 'Monday'),
            (2, 'Tuesday'),
            (3, 'Wednesday'),
            (4, 'Thursday'),
            (5, 'Friday'),
        ]
        for day_code, day_name in days:
            row_slots = []
            for p in timetable_periods:
                row_slots.append({
                    'period': p,
                    'entry': entry_map.get((day_code, p.id)),
                })
            timetable_matrix.append({
                'day_code': day_code,
                'day_name': day_name,
                'slots': row_slots,
            })

    context = {
        'student': student,
        'is_preview': is_preview,
        'all_students': all_students,
        'enrollments': enrollments,
        'current_enrollment': current_enrollment,
        'invoices': invoices,
        'total_invoiced': total_invoiced,
        'total_paid': total_paid,
        'total_due': total_due,
        'unpaid_invoice_due': unpaid_invoice_due,
        'absence_summary': absence_summary,
        'absent_days': absence_summary['absent_days'],
        'absence_fine_per_day': absence_summary['fine_per_day'],
        'absence_fine_total': absence_summary['absence_fine_total'],
        'unbilled_absence_fine': unbilled_absence_fine,
        'marks': marks,
        'exams_data': exams_data,
        'attendance_rate': attendance_rate,
        'attendance_records': attendance_records,
        'timetable_matrix': timetable_matrix,
        'timetable_periods': timetable_periods,
        'notices': notices,
        'qr_svg': get_student_qr_svg(student.admission_number, size=110),
    }
    return render(request, 'students/student_portal.html', context)


CSV_STUDENT_COLUMNS = [
    'roll_number',
    'admission_number',
    'first_name',
    'last_name',
    'class_level',
    'section',
    'gender',
    'date_of_birth',
    'blood_group',
    'religion',
    'privilege',
    'parent_name',
    'parent_phone',
    'parent_email',
    'parent_relation',
    'address',
    'status',
]


@login_required
def export_students_csv(request):
    school = getattr(request, 'school', None)
    response = HttpResponse(content_type='text/csv')
    response['Content-Disposition'] = 'attachment; filename="student_directory.csv"'

    writer = csv.writer(response)
    writer.writerow(CSV_STUDENT_COLUMNS)

    enrollments = StudentEnrollment.objects.filter(get_tenant_school_filter(school, prefix='student__')).select_related('student', 'class_level', 'section', 'session')
    session_id = request.GET.get('session')
    if session_id and str(session_id).isdigit():
        enrollments = enrollments.filter(session_id=int(session_id))
    elif not session_id and request.GET.get('all_sessions') != '1':
        current_session = AcademicSession.objects.filter(get_tenant_school_filter(school), is_current=True).first()
        if current_session and enrollments.filter(session=current_session).exists():
            enrollments = enrollments.filter(session=current_session)

    class_id = request.GET.get('class_level')
    if class_id and str(class_id).isdigit():
        enrollments = enrollments.filter(class_level_id=int(class_id))
    section_id = request.GET.get('section')
    if section_id and str(section_id).isdigit():
        enrollments = enrollments.filter(section_id=int(section_id))
    privilege = request.GET.get('privilege')
    if privilege:
        enrollments = enrollments.filter(student__privilege=privilege)

    enrolled_student_ids = set()
    for enr in enrollments:
        st = enr.student
        enrolled_student_ids.add(st.id)
        writer.writerow([
            enr.roll_number,
            st.admission_number,
            st.first_name,
            st.last_name,
            enr.class_level.name if enr.class_level else '',
            enr.section.name if enr.section else '',
            st.get_gender_display(),
            st.date_of_birth.strftime('%Y-%m-%d') if st.date_of_birth else '',
            st.blood_group or '',
            st.religion or '',
            st.get_privilege_display(),
            st.parent_name,
            st.parent_phone,
            st.parent_email or '',
            st.parent_relation or 'Father',
            st.address.replace('\r', ' ').replace('\n', ' ') if st.address else '',
            'Active' if st.is_active else 'Inactive',
        ])

    # If no specific class or section filter is requested, also include any unenrolled students
    # so a complete backup captures every student profile in the database
    if not class_id and not section_id:
        unenrolled = Student.objects.filter(get_tenant_school_filter(school)).exclude(id__in=enrolled_student_ids)
        if privilege:
            unenrolled = unenrolled.filter(privilege=privilege)
        for st in unenrolled:
            writer.writerow([
                '',
                st.admission_number,
                st.first_name,
                st.last_name,
                '',
                '',
                st.get_gender_display(),
                st.date_of_birth.strftime('%Y-%m-%d') if st.date_of_birth else '',
                st.blood_group or '',
                st.religion or '',
                st.get_privilege_display(),
                st.parent_name,
                st.parent_phone,
                st.parent_email or '',
                st.parent_relation or 'Father',
                st.address.replace('\r', ' ').replace('\n', ' ') if st.address else '',
                'Active' if st.is_active else 'Inactive',
            ])

    return response


@login_required
def student_id_card_pdf(request, student_id):
    school = getattr(request, 'school', None)
    student = get_object_or_404(Student.objects.filter(get_tenant_school_filter(school)), id=student_id)

    # Permission check: Admin, Teacher, or Student viewing their own card
    is_authorized = (
        request.user.is_superuser
        or getattr(request.user, 'role', '') in ['ADMIN', 'TEACHER']
        or (hasattr(request.user, 'student_profile') and request.user.student_profile == student)
    )
    if not is_authorized:
        messages.error(request, "You do not have permission to view or download this ID card.")
        return redirect('student_portal')

    session_id = request.GET.get('session_id')
    session = None
    if session_id and session_id.isdigit():
        session = AcademicSession.objects.filter(get_tenant_school_filter(school), id=int(session_id)).first()

    setting = SchoolSetting.objects.filter(school=school).first() if school else None
    if not setting and school and hasattr(school, 'setting'):
        setting = school.setting
    if not setting:
        setting = SchoolSetting.objects.first() or SchoolSetting(
            school_name="EduManage International School",
            school_motto="Excellence in Education",
            phone="+1 (555) 019-2834"
        )
    pdf_content = generate_single_id_card_pdf(student, session=session, school=setting)

    response = HttpResponse(pdf_content, content_type='application/pdf')
    filename = f"student_id_{student.admission_number}.pdf"
    response['Content-Disposition'] = f'inline; filename="{filename}"'
    return response


@teacher_required
def bulk_id_cards_view(request):
    school = getattr(request, 'school', None)
    sessions = AcademicSession.objects.filter(get_tenant_school_filter(school)).order_by('-start_date')
    classes = ClassLevel.objects.filter(get_tenant_school_filter(school)).order_by('numeric_order')

    session_id = request.GET.get('session')
    if session_id and session_id.isdigit():
        selected_session = AcademicSession.objects.filter(get_tenant_school_filter(school), id=int(session_id)).first()
    else:
        selected_session = AcademicSession.objects.filter(get_tenant_school_filter(school), is_current=True).first() or sessions.first()

    class_id = request.GET.get('class_level')
    selected_class = None
    sections = []
    if class_id and class_id.isdigit():
        selected_class = ClassLevel.objects.filter(get_tenant_school_filter(school), id=int(class_id)).first()
        if selected_class:
            sections = selected_class.sections.all().order_by('name')

    section_id = request.GET.get('section')
    selected_section = None
    if section_id and section_id.isdigit():
        selected_section = Section.objects.filter(id=int(section_id)).first()

    enrollments = StudentEnrollment.objects.filter(get_tenant_school_filter(school, prefix='student__')).select_related('student', 'class_level', 'section', 'session')
    if selected_session:
        enrollments = enrollments.filter(session=selected_session)
    if selected_class:
        enrollments = enrollments.filter(class_level=selected_class)
    if selected_section:
        enrollments = enrollments.filter(section=selected_section)

    enrollments = enrollments.filter(student__is_active=True).order_by(
        'class_level__numeric_order', 'section__name', 'roll_number'
    )

    setting = SchoolSetting.objects.filter(school=school).first() if school else None
    if not setting and school and hasattr(school, 'setting'):
        setting = school.setting
    if not setting:
        setting = SchoolSetting.objects.first() or SchoolSetting(
            school_name="EduManage International School",
            school_motto="Excellence in Education",
            phone="+1 (555) 019-2834"
        )

    enrollments_list = list(enrollments)
    for enr in enrollments_list:
        enr.qr_svg = get_student_qr_svg(enr.student.admission_number, size=52)

    context = {
        'sessions': sessions,
        'selected_session': selected_session,
        'classes': classes,
        'selected_class': selected_class,
        'sections': sections,
        'selected_section': selected_section,
        'enrollments': enrollments_list,
        'total_cards': len(enrollments_list),
        'school': setting,
    }
    return render(request, 'students/bulk_id_cards.html', context)


@teacher_required
def bulk_id_cards_pdf(request):
    school = getattr(request, 'school', None)
    session_id = request.GET.get('session')
    class_id = request.GET.get('class_level')
    section_id = request.GET.get('section')

    session = None
    if session_id and session_id.isdigit():
        session = AcademicSession.objects.filter(get_tenant_school_filter(school), id=int(session_id)).first()
    if not session:
        session = AcademicSession.objects.filter(get_tenant_school_filter(school), is_current=True).first()

    enrollments = StudentEnrollment.objects.filter(get_tenant_school_filter(school, prefix='student__')).select_related('student', 'class_level', 'section', 'session')
    if session:
        enrollments = enrollments.filter(session=session)
    if class_id and class_id.isdigit():
        enrollments = enrollments.filter(class_level_id=int(class_id))
    if section_id and section_id.isdigit():
        enrollments = enrollments.filter(section_id=int(section_id))

    enrollments = enrollments.filter(student__is_active=True).order_by(
        'class_level__numeric_order', 'section__name', 'roll_number'
    )

    if not enrollments.exists():
        messages.warning(request, "No students found matching the selected criteria to generate ID cards.")
        return redirect('bulk_id_cards_view')

    setting = SchoolSetting.objects.filter(school=school).first() if school else None
    if not setting and school and hasattr(school, 'setting'):
        setting = school.setting
    if not setting:
        setting = SchoolSetting.objects.first() or SchoolSetting(
            school_name="EduManage International School",
            school_motto="Excellence in Education",
            phone="+1 (555) 019-2834"
        )
    pdf_content = generate_bulk_id_cards_pdf(enrollments, session=session, school=setting)

    response = HttpResponse(pdf_content, content_type='application/pdf')
    class_label = "all"
    if class_id:
        target_cl = ClassLevel.objects.filter(id=int(class_id)).first()
        if target_cl:
            class_label = target_cl.name.replace(' ', '_')
    response['Content-Disposition'] = f'inline; filename="id_cards_sheet_{class_label}.pdf"'
    return response


def _parse_dob(date_val):
    if not date_val:
        return None
    if isinstance(date_val, (date, datetime)):
        return date_val if isinstance(date_val, date) else date_val.date()
    val_str = str(date_val).strip()
    for fmt in ('%Y-%m-%d', '%d/%m/%Y', '%d-%m-%Y', '%m/%d/%Y', '%Y/%m/%d'):
        try:
            return datetime.strptime(val_str, fmt).date()
        except ValueError:
            continue
    return None


def _normalize_gender(gender_val):
    if not gender_val:
        return 'M'
    val = str(gender_val).strip().upper()
    if val in ('M', 'MALE', 'BOY'):
        return 'M'
    elif val in ('F', 'FEMALE', 'GIRL'):
        return 'F'
    elif val in ('O', 'OTHER'):
        return 'O'
    return 'M'


def _normalize_blood_group(bg_val):
    if not bg_val:
        return None
    val = str(bg_val).strip().upper()
    valid = ['A+', 'A-', 'B+', 'B-', 'O+', 'O-', 'AB+', 'AB-']
    return val if val in valid else None


def _normalize_privilege(priv_val):
    if not priv_val:
        return 'REGULAR'
    val = str(priv_val).strip().upper().replace(' ', '_').replace('-', '_')
    if 'SCHOLAR' in val:
        return 'SCHOLARSHIP'
    elif 'DONOR' in val:
        return 'DONOR_FAMILY'
    elif 'HALF' in val or '50' in val:
        return 'HALF_TUITION'
    elif 'SPECIAL' in val or 'WAIVER' in val:
        return 'SPECIAL_WAIVER'
    for code, label in Student.PRIVILEGE_CHOICES:
        if val == code or val == label.upper().replace(' ', '_'):
            return code
    return 'REGULAR'


@login_required
def download_admission_template_csv(request):
    """Download a pre-formatted CSV template for bulk student admissions."""
    response = HttpResponse(content_type='text/csv; charset=utf-8')
    response['Content-Disposition'] = 'attachment; filename="student_admission_template.csv"'

    writer = csv.writer(response)
    writer.writerow(CSV_STUDENT_COLUMNS)
    writer.writerow([
        '1', 'ADM-2026-0001', 'Rahim', 'Chowdhury', 'Class 6', 'A',
        'Male', '2012-03-15', 'B+', 'Islam', 'Regular',
        'Abdul Chowdhury', '+8801712345678', 'abdul@example.com', 'Father',
        'House 12, Road 5, Dhanmondi, Dhaka', 'Active'
    ])
    writer.writerow([
        '2', 'ADM-2026-0002', 'Nusrat', 'Jahan', 'Class 6', 'A',
        'Female', '2012-07-22', 'O+', 'Islam', 'Scholarship',
        'Farhana Begum', '+8801812345679', 'farhana@example.com', 'Mother',
        'Plot 44, Block C, Mirpur, Dhaka', 'Active'
    ])
    writer.writerow([
        '3', 'ADM-2026-0003', 'Ajoy', 'Kumar', 'Class 6', 'B',
        'Male', '2012-09-10', 'A+', 'Hinduism', 'Donor Family',
        'Bikash Kumar', '+8801912345680', 'bikash@example.com', 'Father',
        'Station Road, Chattogram', 'Active'
    ])
    return response


@login_required
def api_next_admission_number(request):
    """
    API endpoint returning next auto-incremented admission number like ADM-Year-Gradename-001,
    as well as class/section enrollment statistics and existing students count.
    Query parameters:
      session: int (AcademicSession id)
      class_level: int (ClassLevel id)
      section: int (Section id, optional)
      class_name: str (optional)
      year: int/str (optional)
    """
    if not (request.user.is_school_admin or request.user.is_teacher):
        return JsonResponse({'error': 'Unauthorized'}, status=403)

    school = getattr(request, 'school', None)
    session_id = request.GET.get('session')
    class_id = request.GET.get('class_level')
    section_id = request.GET.get('section')
    class_name = request.GET.get('class_name')
    year = request.GET.get('year')

    session = AcademicSession.objects.filter(get_tenant_school_filter(school), id=session_id).first() if session_id and session_id.isdigit() else None
    if not session:
        session = AcademicSession.objects.filter(get_tenant_school_filter(school), is_current=True).first()

    class_level = ClassLevel.objects.filter(get_tenant_school_filter(school), id=class_id).first() if class_id and class_id.isdigit() else None
    section = Section.objects.filter(id=section_id).first() if section_id and section_id.isdigit() else None

    adm_no = generate_next_admission_number(
        class_level=class_level,
        session=session,
        year=year,
        class_name=class_name,
        school=school
    )

    raw_class = class_name
    if not raw_class and class_level and getattr(class_level, 'name', None):
        raw_class = class_level.name
    raw_class = str(raw_class or '')

    m_grade = re.search(r'\d+', raw_class)
    if m_grade:
        grade_code = m_grade.group(0)
    else:
        clean = re.sub(r'[^a-zA-Z0-9]', '', raw_class)
        grade_code = clean if clean else "0"

    y = year
    if not y:
        if session and getattr(session, 'start_date', None):
            y = session.start_date.year
        elif session and getattr(session, 'name', None):
            m = re.search(r'\d{4}', str(session.name))
            y = int(m.group(0)) if m else datetime.now().year
        else:
            y = datetime.now().year

    prefix = f"{y}{grade_code}"

    # Query enrollments for count and roll sequencing
    enrollments_qs = StudentEnrollment.objects.filter(get_tenant_school_filter(school, prefix='student__'), student__is_active=True).select_related('student', 'section', 'class_level')
    if session:
        enrollments_qs = enrollments_qs.filter(session=session)
    if class_level:
        enrollments_qs = enrollments_qs.filter(class_level=class_level)
    if section:
        enrollments_qs = enrollments_qs.filter(section=section)

    count = enrollments_qs.count()
    rolls = list(enrollments_qs.values_list('roll_number', flat=True))
    highest_roll = max(rolls) if rolls else 0
    next_roll = highest_roll + 1

    existing_students = []
    for enr in enrollments_qs.order_by('roll_number')[:50]:
        existing_students.append({
            'roll_number': enr.roll_number,
            'admission_number': enr.student.admission_number,
            'name': enr.student.full_name,
            'section': enr.section.name if enr.section else '',
            'gender': enr.student.get_gender_display(),
            'parent_name': enr.student.parent_name,
            'parent_phone': enr.student.parent_phone,
        })

    suffix = adm_no[len(prefix):] if adm_no.startswith(prefix) else ""
    next_seq = int(suffix) if suffix.isdigit() else 1

    return JsonResponse({
        'admission_number': adm_no,
        'prefix': prefix,
        'year': y,
        'grade': grade_code,
        'next_seq': next_seq,
        'class_name': class_level.name if class_level else '',
        'section_name': section.name if section else '',
        'count': count,
        'highest_roll': highest_roll,
        'next_roll': next_roll,
        'students': existing_students,
    })


def _extract_photos_map(zip_file):
    """
    Extracts image files from an uploaded ZIP archive into an in-memory dictionary.
    Keys are normalized lowercase basenames (without extension) and alphanumeric keys.
    Values are tuples: (original_filename, bytes_data).
    """
    photos_map = {}
    if not zip_file:
        return photos_map

    valid_exts = ('.jpg', '.jpeg', '.png', '.webp', '.gif')
    try:
        with zipfile.ZipFile(zip_file, 'r') as z:
            for zip_info in z.infolist():
                if zip_info.is_dir():
                    continue
                raw_filename = zip_info.filename.split('/')[-1]
                if not raw_filename or raw_filename.startswith('.'):
                    continue
                ext = '.' + raw_filename.rsplit('.', 1)[-1].lower() if '.' in raw_filename else ''
                if ext in valid_exts:
                    data = z.read(zip_info)
                    base = raw_filename.rsplit('.', 1)[0].lower()
                    photos_map[base] = (raw_filename, data)
                    clean_key = re.sub(r'[^a-z0-9]', '', base)
                    if clean_key:
                        photos_map[clean_key] = (raw_filename, data)
    except Exception:
        pass
    return photos_map


def _match_photo_from_map(photos_map, adm_no='', roll=None, first_name='', last_name=''):
    """
    Attempts to match a student's photo from photos_map based on:
      1. Admission number (e.g. ADM-2026-Class8-001)
      2. Roll number (e.g. 1, 01, 001, roll_1, roll1)
      3. Student name (e.g. rahim_chowdhury, rahimchowdhury)
    Returns (filename, bytes_data) or (None, None).
    """
    if not photos_map:
        return None, None

    candidates = []
    # 1. Admission number
    if adm_no:
        clean_adm = adm_no.strip().lower()
        candidates.append(clean_adm)
        candidates.append(re.sub(r'[^a-z0-9]', '', clean_adm))

    # 2. Roll number
    if roll is not None:
        try:
            r_int = int(roll)
            candidates.append(str(r_int))
            candidates.append(f"{r_int:02d}")
            candidates.append(f"{r_int:03d}")
            candidates.append(f"roll_{r_int}")
            candidates.append(f"roll{r_int}")
            candidates.append(f"roll-{r_int}")
        except (ValueError, TypeError):
            pass

    # 3. Name
    fn = (first_name or '').strip().lower()
    ln = (last_name or '').strip().lower()
    if fn and ln:
        candidates.append(f"{fn}_{ln}")
        candidates.append(f"{fn}-{ln}")
        candidates.append(f"{fn}{ln}")
        candidates.append(f"{fn} {ln}")
    elif fn:
        candidates.append(fn)

    for cand in candidates:
        if cand in photos_map:
            return photos_map[cand]
        cand_clean = re.sub(r'[^a-z0-9]', '', cand)
        if cand_clean in photos_map:
            return photos_map[cand_clean]

    return None, None


@login_required
def bulk_student_admission(request):
    """
    Admit multiple students at once with all credentials and academic enrollment.
    Supports fast interactive grid entry and CSV spreadsheet batch upload.
    """
    if not (request.user.is_school_admin or request.user.is_teacher):
        messages.error(request, "Access restricted to school staff and administrators.")
        return redirect('student_list')

    school = getattr(request, 'school', None)
    sessions = AcademicSession.objects.filter(get_tenant_school_filter(school)).order_by('-start_date')
    current_session = AcademicSession.objects.filter(get_tenant_school_filter(school), is_current=True).first() or sessions.first()
    classes = ClassLevel.objects.filter(get_tenant_school_filter(school)).prefetch_related('sections').order_by('numeric_order')

    class_sections_map = {}
    for cl in classes:
        cl.student_count = cl.enrolled_students.filter(get_tenant_school_filter(school, prefix='student__'), session=current_session).count()
        class_sections_map[cl.id] = []
        for s in cl.sections.all():
            sec_count = StudentEnrollment.objects.filter(
                get_tenant_school_filter(school, prefix='student__'),
                session=current_session, class_level=cl, section=s
            ).count()
            class_sections_map[cl.id].append({
                'id': s.id,
                'name': s.name,
                'count': sec_count,
            })

    if request.method == 'POST':
        action = request.POST.get('action', 'grid_admission')

        if action == 'grid_admission':
            session_id = request.POST.get('session')
            class_level_id = request.POST.get('class_level')
            section_id = request.POST.get('section')
            photos_zip = request.FILES.get('photos_zip')
            photos_map = _extract_photos_map(photos_zip) if photos_zip else {}

            session = AcademicSession.objects.filter(get_tenant_school_filter(school), id=session_id).first() if session_id else None
            class_level = ClassLevel.objects.filter(get_tenant_school_filter(school), id=class_level_id).first() if class_level_id else None
            section = Section.objects.filter(id=section_id, class_level=class_level).first() if section_id and class_level else None

            if not session:
                messages.error(request, "Please select an Academic Session.")
                return redirect('bulk_student_admission')
            if not class_level:
                messages.error(request, "Please select a Class / Grade.")
                return redirect('bulk_student_admission')
            if not section:
                messages.error(request, "Please select a valid Section for the chosen Class.")
                return redirect('bulk_student_admission')

            row_ids = request.POST.getlist('row_id')
            roll_numbers = request.POST.getlist('roll_number')
            admission_numbers = request.POST.getlist('admission_number')
            first_names = request.POST.getlist('first_name')
            last_names = request.POST.getlist('last_name')
            genders = request.POST.getlist('gender')
            dobs = request.POST.getlist('date_of_birth')
            blood_groups = request.POST.getlist('blood_group')
            religions = request.POST.getlist('religion')
            privileges = request.POST.getlist('privilege')
            parent_names = request.POST.getlist('parent_name')
            parent_phones = request.POST.getlist('parent_phone')
            parent_emails = request.POST.getlist('parent_email')
            parent_relations = request.POST.getlist('parent_relation')
            addresses = request.POST.getlist('address')
            groups = request.POST.getlist('group')
            fourth_subjects = request.POST.getlist('fourth_subject')

            total_submitted = max(len(roll_numbers), len(admission_numbers), len(first_names))
            errors = []
            valid_rows = []
            seen_admission_numbers = set()
            seen_roll_numbers = set()

            section_inferred_group = None
            if is_senior_group_class(class_level) and section:
                sec_lower = section.name.lower()
                if 'science' in sec_lower:
                    section_inferred_group = 'Science'
                elif 'humanities' in sec_lower or 'arts' in sec_lower:
                    section_inferred_group = 'Humanities'
                elif 'business' in sec_lower or 'commerce' in sec_lower:
                    section_inferred_group = 'Business Studies'

            for i in range(total_submitted):
                row_num = i + 1
                rid = row_ids[i].strip() if i < len(row_ids) else str(row_num)
                row_photo = request.FILES.get(f'photo_{rid}')
                fname = first_names[i].strip() if i < len(first_names) else ''
                lname = last_names[i].strip() if i < len(last_names) else ''
                adm_no = admission_numbers[i].strip() if i < len(admission_numbers) else ''
                roll_str = roll_numbers[i].strip() if i < len(roll_numbers) else ''
                gender_str = genders[i].strip() if i < len(genders) else ''
                dob_str = dobs[i].strip() if i < len(dobs) else ''
                bg_str = blood_groups[i].strip() if i < len(blood_groups) else ''
                rel_str = religions[i].strip() if i < len(religions) else ''
                priv_str = privileges[i].strip() if i < len(privileges) else 'REGULAR'
                p_name = parent_names[i].strip() if i < len(parent_names) else ''
                p_phone = parent_phones[i].strip() if i < len(parent_phones) else ''
                p_email = parent_emails[i].strip() if i < len(parent_emails) else ''
                p_rel = parent_relations[i].strip() if i < len(parent_relations) else 'Father'
                addr = addresses[i].strip() if i < len(addresses) else ''
                raw_group = groups[i].strip() if i < len(groups) else ''
                raw_fourth = fourth_subjects[i].strip() if i < len(fourth_subjects) else ''

                # Skip completely blank rows
                if not any([fname, lname, adm_no, roll_str, p_name, addr]):
                    continue

                row_errors = []
                # Validate roll number
                if not roll_str:
                    row_errors.append("Roll number is required")
                else:
                    try:
                        roll = int(roll_str)
                        if roll <= 0:
                            row_errors.append("Roll number must be greater than zero")
                        elif roll in seen_roll_numbers:
                            row_errors.append(f"Duplicate roll number {roll} in submission")
                        elif StudentEnrollment.objects.filter(session=session, section=section, roll_number=roll).exists():
                            row_errors.append(f"Roll number {roll} already taken in {class_level.name} - Section {section.name}")
                        else:
                            seen_roll_numbers.add(roll)
                    except ValueError:
                        row_errors.append(f"Roll '{roll_str}' is not a valid number")

                # Validate admission number (auto-generate if blank)
                if not adm_no:
                    adm_no = generate_next_admission_number(
                        class_level=class_level,
                        session=session,
                        existing_in_batch=seen_admission_numbers,
                        school=school
                    )
                if adm_no in seen_admission_numbers:
                    row_errors.append(f"Duplicate admission number '{adm_no}' in submission")
                elif Student.objects.filter(get_tenant_school_filter(school), admission_number=adm_no).exists():
                    row_errors.append(f"Admission number '{adm_no}' already exists in database")
                else:
                    seen_admission_numbers.add(adm_no)

                if not fname:
                    row_errors.append("First name is required")
                if not lname:
                    row_errors.append("Last name is required")

                dob = None
                if dob_str:
                    dob = _parse_dob(dob_str)
                    if not dob:
                        row_errors.append(f"Invalid Date of Birth '{dob_str}' (expected YYYY-MM-DD)")

                if not p_name:
                    row_errors.append("Parent / Guardian name is required")
                if not p_phone:
                    row_errors.append("Parent phone number is required")
                if not addr:
                    row_errors.append("Residential address is required")

                eff_group = None
                resolved_fourth = None
                if is_senior_group_class(class_level):
                    eff_group = raw_group or section_inferred_group or None
                    if raw_fourth or eff_group:
                        resolved_fourth, err_fourth = resolve_fourth_subject(
                            school=school, class_level=class_level, group=eff_group, raw_value=raw_fourth
                        )
                        if err_fourth:
                            row_errors.append(err_fourth)

                if row_errors:
                    errors.append(f"Row {row_num}: " + "; ".join(row_errors))
                else:
                    valid_rows.append({
                        'admission_number': adm_no,
                        'first_name': fname,
                        'last_name': lname,
                        'gender': _normalize_gender(gender_str),
                        'date_of_birth': dob,
                        'blood_group': _normalize_blood_group(bg_str),
                        'religion': rel_str or None,
                        'privilege': _normalize_privilege(priv_str),
                        'parent_name': p_name,
                        'parent_phone': p_phone,
                        'parent_email': p_email or None,
                        'parent_relation': p_rel or "Father",
                        'address': addr,
                        'roll_number': roll,
                        'photo_file': row_photo,
                        'group': eff_group,
                        'fourth_subject': resolved_fourth,
                    })

            if not valid_rows and not errors:
                messages.error(request, "No student records were submitted. Please enter at least one student.")
                return redirect('bulk_student_admission')

            if errors:
                for err in errors[:8]:
                    messages.error(request, err)
                if len(errors) > 8:
                    messages.error(request, f"...and {len(errors) - 8} more errors.")
                return redirect('bulk_student_admission')

            with transaction.atomic():
                for item in valid_rows:
                    roll = item.pop('roll_number')
                    photo_file = item.pop('photo_file', None)
                    group_val = item.pop('group', None)
                    fourth_sub = item.pop('fourth_subject', None)
                    if school and 'school' not in item:
                        item['school'] = school
                    student = Student.objects.create(**item)
                    if photo_file:
                        student.photo = photo_file
                        student.save(update_fields=['photo'])
                    elif photos_map:
                        match_name, match_bytes = _match_photo_from_map(
                            photos_map,
                            adm_no=student.admission_number,
                            roll=roll,
                            first_name=student.first_name,
                            last_name=student.last_name
                        )
                        if match_bytes:
                            student.photo.save(match_name, ContentFile(match_bytes), save=True)

                    StudentEnrollment.objects.create(
                        student=student,
                        session=session,
                        class_level=class_level,
                        section=section,
                        roll_number=roll,
                        group=group_val,
                        fourth_subject=fourth_sub,
                    )

            messages.success(
                request,
                f"Successfully admitted and enrolled {len(valid_rows)} students into {class_level.name} - Section {section.name}!"
            )
            return redirect(f"{reverse('student_list')}?session={session.id}&class_level={class_level.id}")

        elif action == 'csv_admission':
            csv_file = request.FILES.get('csv_file')
            photos_zip = request.FILES.get('photos_zip')
            photos_map = _extract_photos_map(photos_zip) if photos_zip else {}
            update_existing = request.POST.get('update_existing') in ['1', 'true', 'True', 'on', True]

            if not csv_file:
                messages.error(request, "Please select a CSV file to upload.")
                return redirect('bulk_student_admission')

            if not csv_file.name.lower().endswith('.csv'):
                messages.error(request, "Uploaded file must have a .csv extension.")
                return redirect('bulk_student_admission')

            session_id = request.POST.get('session')
            class_level_id = request.POST.get('class_level')
            section_id = request.POST.get('section')

            default_session = AcademicSession.objects.filter(get_tenant_school_filter(school), id=session_id).first() if session_id else current_session
            if not default_session:
                default_session = AcademicSession.objects.filter(get_tenant_school_filter(school)).first()
            default_class = ClassLevel.objects.filter(get_tenant_school_filter(school), id=class_level_id).first() if class_level_id else None
            default_section = Section.objects.filter(id=section_id, class_level=default_class).first() if section_id and default_class else None

            try:
                raw_bytes = csv_file.read()
                try:
                    text_content = raw_bytes.decode('utf-8-sig')
                except UnicodeDecodeError:
                    text_content = raw_bytes.decode('latin-1', errors='replace')

                reader = csv.reader(io.StringIO(text_content))
                raw_headers = next(reader, None)
                if not raw_headers:
                    messages.error(request, "The uploaded CSV file is empty.")
                    return redirect('bulk_student_admission')

                headers = [h.strip().lower().replace(' ', '_').replace('-', '_') for h in raw_headers]
                dict_reader = csv.DictReader(io.StringIO(text_content), fieldnames=headers)
                next(dict_reader)  # skip header row

                errors = []
                valid_rows = []
                seen_admission_numbers = set()
                seen_rolls_by_section = {}

                for line_idx, row in enumerate(dict_reader, start=2):
                    if not any(v.strip() for v in row.values() if v):
                        continue

                    roll_str = (row.get('roll_number') or row.get('roll') or row.get('roll_no') or '').strip()
                    adm_no = (row.get('admission_number') or row.get('admission_no') or row.get('admission_id') or '').strip()
                    fname = (row.get('first_name') or row.get('firstname') or row.get('first') or '').strip()
                    lname = (row.get('last_name') or row.get('lastname') or row.get('last') or '').strip()
                    gender_str = (row.get('gender') or row.get('sex') or '').strip()
                    dob_str = (row.get('date_of_birth') or row.get('dob') or row.get('birth_date') or '').strip()
                    bg_str = (row.get('blood_group') or row.get('blood') or row.get('bloodgroup') or '').strip()
                    rel_str = (row.get('religion') or '').strip()
                    priv_str = (row.get('privilege') or row.get('previlege') or row.get('category') or 'REGULAR').strip()
                    p_name = (row.get('parent_name') or row.get('guardian_name') or row.get('father_name') or '').strip()
                    p_phone = (row.get('parent_phone') or row.get('guardian_phone') or row.get('phone') or '').strip()
                    p_email = (row.get('parent_email') or row.get('email') or '').strip()
                    p_rel = (row.get('parent_relation') or row.get('relation') or 'Father').strip()
                    addr = (row.get('address') or '').strip()
                    status_str = (row.get('status') or '').strip().lower()
                    is_active = False if status_str in ('inactive', 'disabled', 'archived', 'false', '0') else True
                    group_str = (row.get('group') or row.get('stream') or row.get('academic_group') or '').strip()
                    if group_str:
                        gl = group_str.lower()
                        if 'sci' in gl:
                            group_str = 'Science'
                        elif 'hum' in gl or 'art' in gl:
                            group_str = 'Humanities'
                        elif 'bus' in gl or 'com' in gl:
                            group_str = 'Business Studies'
                    fourth_subject_str = (row.get('fourth_subject') or row.get('optional_subject') or row.get('4th_subject') or '').strip()

                    # Backward compatibility fallback for merged full_name / name column
                    if not fname and not lname:
                        full_name = (row.get('full_name') or row.get('name') or '').strip()
                        if full_name:
                            parts = full_name.split(maxsplit=1)
                            fname = parts[0]
                            lname = parts[1] if len(parts) > 1 else '.'

                    row_session_name = (row.get('session') or row.get('academic_session') or '').strip()
                    row_class_name = (row.get('class_level') or row.get('class') or row.get('class_name') or row.get('grade') or '').strip()
                    row_sec_name = (row.get('section') or row.get('section_name') or '').strip()

                    target_session = default_session
                    if row_session_name:
                        matched_session = AcademicSession.objects.filter(get_tenant_school_filter(school), name__iexact=row_session_name).first()
                        if matched_session:
                            target_session = matched_session

                    if not target_session:
                        errors.append(f"Line {line_idx}: Academic Session is required (select in form or specify in CSV).")
                        continue

                    target_class = default_class
                    if row_class_name:
                        target_class = ClassLevel.objects.filter(get_tenant_school_filter(school), name__iexact=row_class_name).first()
                        if not target_class:
                            target_class = ClassLevel.objects.filter(get_tenant_school_filter(school), name__icontains=row_class_name).first()
                        if not target_class:
                            errors.append(f"Line {line_idx}: Class '{row_class_name}' does not exist.")
                            continue

                    if not target_class:
                        errors.append(f"Line {line_idx}: Class / Grade is required (specify in form or CSV).")
                        continue

                    target_section = default_section if default_section and default_section.class_level == target_class else None
                    if row_sec_name:
                        target_section = Section.objects.filter(class_level=target_class, name__iexact=row_sec_name).first()
                        if not target_section:
                            errors.append(f"Line {line_idx}: Section '{row_sec_name}' does not exist in {target_class.name}.")
                            continue

                    if not target_section:
                        target_section = target_class.sections.first()

                    if not target_section:
                        errors.append(f"Line {line_idx}: Section is required for {target_class.name}.")
                        continue

                    line_errors = []

                    existing_student = None
                    if adm_no:
                        existing_student = Student.objects.filter(get_tenant_school_filter(school), admission_number=adm_no).first()

                    if not roll_str:
                        line_errors.append("Roll number is required")
                    else:
                        try:
                            roll = int(roll_str)
                            if roll <= 0:
                                line_errors.append("Roll number must be greater than zero")
                            else:
                                sec_key = (target_session.id, target_section.id)
                                if sec_key not in seen_rolls_by_section:
                                    seen_rolls_by_section[sec_key] = set()
                                if roll in seen_rolls_by_section[sec_key]:
                                    line_errors.append(f"Duplicate roll number {roll} in Section {target_section.name}")
                                else:
                                    roll_query = StudentEnrollment.objects.filter(
                                        session=target_session, section=target_section, roll_number=roll
                                    )
                                    if existing_student:
                                        roll_query = roll_query.exclude(student=existing_student)
                                    if roll_query.exists():
                                        conflict_enr = roll_query.first()
                                        line_errors.append(f"Roll number {roll} already taken in {target_class.name}-{target_section.name} by {conflict_enr.student.full_name}")
                                    else:
                                        seen_rolls_by_section[sec_key].add(roll)
                        except ValueError:
                            line_errors.append(f"Roll '{roll_str}' is not a valid integer")

                    # Validate admission number (auto-generate if blank)
                    if not adm_no:
                        adm_no = generate_next_admission_number(
                            class_level=target_class,
                            session=target_session,
                            existing_in_batch=seen_admission_numbers,
                            school=school
                        )
                    if adm_no in seen_admission_numbers:
                        line_errors.append(f"Duplicate admission number '{adm_no}' in file")
                    elif existing_student and not update_existing:
                        line_errors.append(f"Admission number '{adm_no}' already exists in database (check 'Update existing records' to update)")
                    else:
                        seen_admission_numbers.add(adm_no)

                    if not fname:
                        line_errors.append("First name is required")
                    if not lname:
                        line_errors.append("Last name is required")

                    dob = None
                    if dob_str:
                        dob = _parse_dob(dob_str)
                        if not dob:
                            line_errors.append(f"Invalid Date of Birth '{dob_str}' (expected YYYY-MM-DD)")

                    if not p_name:
                        p_name = f"Guardian of {fname}"
                    if not p_phone:
                        p_phone = "NA"
                    if not addr:
                        addr = "Khama"

                    eff_group = None
                    resolved_fourth = None
                    if is_senior_group_class(target_class):
                        eff_group = group_str or None
                        if not eff_group and target_section:
                            sec_lower = target_section.name.lower()
                            if 'science' in sec_lower:
                                eff_group = 'Science'
                            elif 'humanities' in sec_lower or 'arts' in sec_lower:
                                eff_group = 'Humanities'
                            elif 'business' in sec_lower or 'commerce' in sec_lower:
                                eff_group = 'Business Studies'
                        if fourth_subject_str or eff_group:
                            resolved_fourth, err_fourth = resolve_fourth_subject(
                                school=school, class_level=target_class, group=eff_group, raw_value=fourth_subject_str
                            )
                            if err_fourth:
                                line_errors.append(err_fourth)

                    if line_errors:
                        errors.append(f"Line {line_idx}: " + "; ".join(line_errors))
                    else:
                        valid_rows.append({
                            'student_data': {
                                'admission_number': adm_no,
                                'first_name': fname,
                                'last_name': lname,
                                'gender': _normalize_gender(gender_str),
                                'date_of_birth': dob,
                                'blood_group': _normalize_blood_group(bg_str),
                                'religion': rel_str or None,
                                'privilege': _normalize_privilege(priv_str),
                                'parent_name': p_name,
                                'parent_phone': p_phone,
                                'parent_email': p_email or None,
                                'parent_relation': p_rel or "Father",
                                'address': addr,
                                'is_active': is_active,
                                'school': school,
                            },
                            'existing_student': existing_student if update_existing else None,
                            'session': target_session,
                            'class_level': target_class,
                            'section': target_section,
                            'roll_number': roll,
                            'group': eff_group,
                            'fourth_subject': resolved_fourth,
                        })

                if not valid_rows and not errors:
                    messages.error(request, "No valid student records found in the CSV file.")
                    return redirect('bulk_student_admission')

                if errors:
                    for err in errors[:8]:
                        messages.error(request, err)
                    if len(errors) > 8:
                        messages.error(request, f"...and {len(errors) - 8} more errors.")
                    return redirect('bulk_student_admission')

                created_count = 0
                updated_count = 0

                with transaction.atomic():
                    for item in valid_rows:
                        student_data = item['student_data']
                        existing_st = item['existing_student']
                        if existing_st:
                            for field, val in student_data.items():
                                setattr(existing_st, field, val)
                            existing_st.save()
                            student = existing_st
                            updated_count += 1
                        else:
                            student = Student.objects.create(**student_data)
                            created_count += 1

                        if photos_map:
                            match_name, match_bytes = _match_photo_from_map(
                                photos_map,
                                adm_no=student.admission_number,
                                roll=item['roll_number'],
                                first_name=student.first_name,
                                last_name=student.last_name
                            )
                            if match_bytes:
                                student.photo.save(match_name, ContentFile(match_bytes), save=True)

                        StudentEnrollment.objects.update_or_create(
                            student=student,
                            session=item['session'],
                            defaults={
                                'class_level': item['class_level'],
                                'section': item['section'],
                                'roll_number': item['roll_number'],
                                'group': item.get('group') or None,
                                'fourth_subject': item.get('fourth_subject') or None,
                            }
                        )

                        # Auto-generate portal login account
                        create_or_link_student_account(student)

                if updated_count > 0 and created_count > 0:
                    msg = f"Successfully imported {len(valid_rows)} students ({created_count} added, {updated_count} updated) via CSV upload!"
                elif updated_count > 0:
                    msg = f"Successfully updated {updated_count} student records via CSV upload!"
                else:
                    msg = f"Successfully admitted and enrolled {created_count} students via CSV upload!"
                messages.success(request, msg)
                return redirect('student_list')

            except Exception as e:
                messages.error(request, f"Error processing CSV file: {str(e)}")
                return redirect('bulk_student_admission')

    context = {
        'sessions': sessions,
        'current_session': current_session,
        'classes': classes,
        'class_sections_json': json.dumps(class_sections_map),
        'fourth_subjects_json': json.dumps(get_fourth_subjects_payload(school)),
        'blood_groups': Student.BLOOD_GROUPS,
        'privileges': Student.PRIVILEGE_CHOICES,
    }
    return render(request, 'students/bulk_admission.html', context)


BULK_EDIT_COLUMNS = [
    {'key': 'roll_number', 'label': 'Roll No', 'default': True},
    {'key': 'section', 'label': 'Section', 'default': True},
    {'key': 'group', 'label': 'Group (9-10)', 'default': True},
    {'key': 'fourth_subject', 'label': '4th Subject (9-10)', 'default': True},
    {'key': 'admission_number', 'label': 'Admission No', 'default': False},
    {'key': 'first_name', 'label': 'First Name', 'default': True},
    {'key': 'last_name', 'label': 'Last Name', 'default': True},
    {'key': 'gender', 'label': 'Gender', 'default': True},
    {'key': 'date_of_birth', 'label': 'Date of Birth', 'default': False},
    {'key': 'blood_group', 'label': 'Blood Group', 'default': False},
    {'key': 'religion', 'label': 'Religion', 'default': True},
    {'key': 'privilege', 'label': 'Privilege', 'default': False},
    {'key': 'parent_name', 'label': 'Parent Name', 'default': True},
    {'key': 'parent_phone', 'label': 'Parent Phone', 'default': True},
    {'key': 'parent_email', 'label': 'Parent Email', 'default': False},
    {'key': 'parent_relation', 'label': 'Relation', 'default': False},
    {'key': 'address', 'label': 'Address', 'default': False},
    {'key': 'is_active', 'label': 'Status', 'default': False},
    {'key': 'photo', 'label': 'Photo', 'default': False},
]


@login_required
def bulk_student_edit(request):
    """
    Spreadsheet-style bulk editor for existing students and their session enrollments.
    Supports filtering both target student rows (session, class, section, group, search)
    and which columns are displayed and updated.
    """
    if not (request.user.is_school_admin or request.user.is_teacher):
        messages.error(request, "Access restricted to school staff and administrators.")
        return redirect('student_list')

    school = getattr(request, 'school', None)
    sessions = AcademicSession.objects.filter(get_tenant_school_filter(school)).order_by('-start_date')
    current_session = AcademicSession.objects.filter(get_tenant_school_filter(school), is_current=True).first() or sessions.first()
    classes = ClassLevel.objects.filter(get_tenant_school_filter(school)).prefetch_related('sections').order_by('numeric_order')

    session_id = request.GET.get('session') or request.POST.get('filter_session')
    if session_id and str(session_id).isdigit():
        selected_session = AcademicSession.objects.filter(get_tenant_school_filter(school), id=int(session_id)).first() or current_session
    else:
        selected_session = current_session

    class_id = request.GET.get('class_level') or request.POST.get('filter_class_level')
    selected_class = ClassLevel.objects.filter(get_tenant_school_filter(school), id=int(class_id)).first() if class_id and str(class_id).isdigit() else None

    section_id = request.GET.get('section') or request.POST.get('filter_section')
    selected_section = Section.objects.filter(id=int(section_id), class_level=selected_class).first() if (section_id and str(section_id).isdigit() and selected_class) else None

    group_filter = (request.GET.get('group') or request.POST.get('filter_group') or '').strip()
    search_query = (request.GET.get('q') or request.POST.get('filter_q') or '').strip()

    valid_col_keys = {c['key'] for c in BULK_EDIT_COLUMNS}
    raw_cols = request.GET.get('cols', '').strip()
    if raw_cols:
        active_columns = [c.strip() for c in raw_cols.split(',') if c.strip() in valid_col_keys]
    else:
        active_columns = [c['key'] for c in BULK_EDIT_COLUMNS if c['default']]
    if not active_columns:
        active_columns = [c['key'] for c in BULK_EDIT_COLUMNS if c['default']]

    class_sections_map = {}
    for cl in classes:
        class_sections_map[cl.id] = [
            {'id': s.id, 'name': s.name}
            for s in cl.sections.all().order_by('name')
        ]

    if request.method == 'POST':
        posted_cols_raw = request.POST.getlist('visible_columns')
        if len(posted_cols_raw) == 1 and ',' in posted_cols_raw[0]:
            posted_cols_raw = [c.strip() for c in posted_cols_raw[0].split(',') if c.strip()]
        edit_cols = [c for c in posted_cols_raw if c in valid_col_keys]
        if not edit_cols:
            edit_cols = active_columns

        enrollment_ids = [int(eid) for eid in request.POST.getlist('enrollment_id') if str(eid).isdigit()]
        if not enrollment_ids:
            messages.error(request, "No student rows were submitted for editing.")
            return redirect('bulk_student_edit')

        enr_map = {
            e.id: e
            for e in StudentEnrollment.objects.filter(
                get_tenant_school_filter(school, prefix='student__'),
                id__in=enrollment_ids
            ).select_related('student', 'session', 'class_level', 'section', 'fourth_subject')
        }

        edit_set = set(edit_cols)
        errors = []
        updates = []
        seen_adm_nos = {}
        seen_rolls_by_sec = {}

        # First pass: determine target sections & rolls so swapped rolls inside same batch validate cleanly
        for eid in enrollment_ids:
            enr = enr_map.get(eid)
            if not enr:
                errors.append(f"Enrollment ID {eid} not found or outside school access.")
                continue

            st = enr.student
            row_label = f"{st.full_name} (Roll #{enr.roll_number})"
            row_errors = []

            new_adm = st.admission_number
            if 'admission_number' in edit_set:
                val = request.POST.get(f'admission_number_{eid}', '').strip()
                if not val:
                    row_errors.append("Admission number cannot be blank")
                elif val in seen_adm_nos and seen_adm_nos[val] != st.id:
                    row_errors.append(f"Duplicate admission number '{val}' in submission")
                elif Student.objects.filter(get_tenant_school_filter(school), admission_number=val).exclude(id=st.id).exists():
                    row_errors.append(f"Admission number '{val}' already belongs to another student")
                else:
                    seen_adm_nos[val] = st.id
                    new_adm = val

            new_fname = st.first_name
            if 'first_name' in edit_set:
                val = request.POST.get(f'first_name_{eid}', '').strip()
                if not val:
                    row_errors.append("First name is required")
                else:
                    new_fname = val

            new_lname = st.last_name
            if 'last_name' in edit_set:
                val = request.POST.get(f'last_name_{eid}', '').strip()
                if not val:
                    row_errors.append("Last name is required")
                else:
                    new_lname = val

            new_gender = st.gender
            if 'gender' in edit_set:
                val = request.POST.get(f'gender_{eid}', '').strip()
                new_gender = _normalize_gender(val) if val else st.gender

            new_dob = st.date_of_birth
            if 'date_of_birth' in edit_set:
                dob_str = request.POST.get(f'date_of_birth_{eid}', '').strip()
                if dob_str:
                    parsed = _parse_dob(dob_str)
                    if not parsed:
                        row_errors.append(f"Invalid Date of Birth '{dob_str}'")
                    else:
                        new_dob = parsed
                else:
                    new_dob = None

            new_bg = st.blood_group
            if 'blood_group' in edit_set:
                new_bg = _normalize_blood_group(request.POST.get(f'blood_group_{eid}', '').strip())

            new_rel = st.religion
            if 'religion' in edit_set:
                new_rel = request.POST.get(f'religion_{eid}', '').strip() or None

            new_priv = st.privilege
            if 'privilege' in edit_set:
                new_priv = _normalize_privilege(request.POST.get(f'privilege_{eid}', '').strip())

            new_pname = st.parent_name
            if 'parent_name' in edit_set:
                val = request.POST.get(f'parent_name_{eid}', '').strip()
                if not val:
                    row_errors.append("Parent name is required")
                else:
                    new_pname = val

            new_pphone = st.parent_phone
            if 'parent_phone' in edit_set:
                val = request.POST.get(f'parent_phone_{eid}', '').strip()
                if not val:
                    row_errors.append("Parent phone is required")
                else:
                    new_pphone = val

            new_pemail = st.parent_email
            if 'parent_email' in edit_set:
                new_pemail = request.POST.get(f'parent_email_{eid}', '').strip() or None

            new_prel = st.parent_relation
            if 'parent_relation' in edit_set:
                new_prel = request.POST.get(f'parent_relation_{eid}', '').strip() or 'Father'

            new_addr = st.address
            if 'address' in edit_set:
                val = request.POST.get(f'address_{eid}', '').strip()
                if not val:
                    row_errors.append("Address is required")
                else:
                    new_addr = val

            new_active = st.is_active
            if 'is_active' in edit_set:
                new_active = request.POST.get(f'is_active_{eid}') in ('1', 'true', 'True', 'on')

            new_sec = enr.section
            if 'section' in edit_set:
                sec_val = request.POST.get(f'section_{eid}', '').strip()
                if sec_val and sec_val.isdigit():
                    sec_obj = Section.objects.filter(id=int(sec_val), class_level=enr.class_level).first()
                    if not sec_obj:
                        row_errors.append("Selected section does not belong to student's class")
                    else:
                        new_sec = sec_obj

            new_roll = enr.roll_number
            if 'roll_number' in edit_set:
                roll_str = request.POST.get(f'roll_number_{eid}', '').strip()
                try:
                    r_val = int(roll_str)
                    if r_val <= 0:
                        row_errors.append("Roll number must be greater than zero")
                    else:
                        new_roll = r_val
                except (TypeError, ValueError):
                    row_errors.append(f"Invalid roll number '{roll_str}'")

            if ('roll_number' in edit_set or 'section' in edit_set) and new_sec:
                sec_key = (enr.session_id, new_sec.id)
                seen_rolls_by_sec.setdefault(sec_key, {})
                if new_roll in seen_rolls_by_sec[sec_key] and seen_rolls_by_sec[sec_key][new_roll] != eid:
                    row_errors.append(f"Duplicate Roll #{new_roll} in Section {new_sec.name}")
                else:
                    conflict = StudentEnrollment.objects.filter(
                        session=enr.session, section=new_sec, roll_number=new_roll
                    ).exclude(id__in=enrollment_ids).first()
                    if conflict:
                        row_errors.append(
                            f"Roll #{new_roll} in Section {new_sec.name} already belongs to {conflict.student.full_name}"
                        )
                    else:
                        seen_rolls_by_sec[sec_key][new_roll] = eid

            new_group = enr.group
            new_fourth = enr.fourth_subject
            if not is_senior_group_class(enr.class_level):
                new_group = None
                new_fourth = None
            else:
                if 'group' in edit_set:
                    new_group = (request.POST.get(f'group_{eid}', '') or '').strip() or None
                if 'fourth_subject' in edit_set:
                    raw_4th = (request.POST.get(f'fourth_subject_{eid}', '') or '').strip()
                    if raw_4th or new_group:
                        res_4th, err_4th = resolve_fourth_subject(
                            school=school, class_level=enr.class_level, group=new_group, raw_value=raw_4th
                        )
                        if err_4th:
                            row_errors.append(err_4th)
                        else:
                            new_fourth = res_4th
                    else:
                        new_fourth = None
                elif 'group' in edit_set:
                    # Group changed while 4th-subject column was hidden: ensure existing 4th subject remains valid or auto-default
                    res_4th, err_4th = resolve_fourth_subject(
                        school=school, class_level=enr.class_level, group=new_group, raw_value=new_fourth
                    )
                    if err_4th:
                        res_4th, _ = resolve_fourth_subject(
                            school=school, class_level=enr.class_level, group=new_group, raw_value=None
                        )
                    new_fourth = res_4th

            photo_file = request.FILES.get(f'photo_{eid}') if 'photo' in edit_set else None
            clear_photo = (request.POST.get(f'clear_photo_{eid}') == '1') if 'photo' in edit_set else False

            if row_errors:
                errors.append(f"{row_label}: " + "; ".join(row_errors))
            else:
                updates.append({
                    'enr': enr,
                    'student_fields': {
                        'admission_number': new_adm,
                        'first_name': new_fname,
                        'last_name': new_lname,
                        'gender': new_gender,
                        'date_of_birth': new_dob,
                        'blood_group': new_bg,
                        'religion': new_rel,
                        'privilege': new_priv,
                        'parent_name': new_pname,
                        'parent_phone': new_pphone,
                        'parent_email': new_pemail,
                        'parent_relation': new_prel,
                        'address': new_addr,
                        'is_active': new_active,
                    },
                    'enrollment_fields': {
                        'section': new_sec,
                        'roll_number': new_roll,
                        'group': new_group,
                        'fourth_subject': new_fourth,
                    },
                    'photo_file': photo_file,
                    'clear_photo': clear_photo,
                })

        from urllib.parse import urlencode
        query_params = {}
        if selected_session:
            query_params['session'] = selected_session.id
        if selected_class:
            query_params['class_level'] = selected_class.id
        if selected_section:
            query_params['section'] = selected_section.id
        if group_filter:
            query_params['group'] = group_filter
        if search_query:
            query_params['q'] = search_query
        if edit_cols:
            query_params['cols'] = ','.join(edit_cols)
        redirect_url = reverse('bulk_student_edit') + (f"?{urlencode(query_params)}" if query_params else "")

        if errors:
            for err in errors[:8]:
                messages.error(request, err)
            if len(errors) > 8:
                messages.error(request, f"...and {len(errors) - 8} more errors.")
            return redirect(redirect_url)

        with transaction.atomic():
            # Two-step roll saving avoids transient unique collisions if two rows swapped rolls
            if 'roll_number' in edit_set or 'section' in edit_set:
                for idx, item in enumerate(updates):
                    enr = item['enr']
                    StudentEnrollment.objects.filter(id=enr.id).update(roll_number=1000000 + enr.id + idx)

            updated_count = 0
            for item in updates:
                enr = item['enr']
                st = enr.student
                for field, val in item['student_fields'].items():
                    setattr(st, field, val)
                if item['clear_photo'] and not item['photo_file']:
                    if st.photo:
                        st.photo.delete(save=False)
                    st.photo = None
                elif item['photo_file']:
                    st.photo = item['photo_file']
                st.save()

                for field, val in item['enrollment_fields'].items():
                    setattr(enr, field, val)
                enr.save()
                updated_count += 1

        messages.success(request, f"Successfully updated {updated_count} student record(s)!")
        return redirect(redirect_url)

    enrollments_qs = StudentEnrollment.objects.filter(
        get_tenant_school_filter(school, prefix='student__')
    ).select_related('student', 'session', 'class_level', 'section', 'fourth_subject')

    if selected_session:
        enrollments_qs = enrollments_qs.filter(session=selected_session)
    if selected_class:
        enrollments_qs = enrollments_qs.filter(class_level=selected_class)
    if selected_section:
        enrollments_qs = enrollments_qs.filter(section=selected_section)
    if group_filter:
        enrollments_qs = enrollments_qs.filter(group=group_filter)
    if search_query:
        from django.db.models import Q
        enrollments_qs = enrollments_qs.filter(
            Q(student__first_name__icontains=search_query)
            | Q(student__last_name__icontains=search_query)
            | Q(student__admission_number__icontains=search_query)
            | Q(student__parent_phone__icontains=search_query)
        )

    enrollments = list(
        enrollments_qs.order_by('class_level__numeric_order', 'section__name', 'roll_number')[:200]
    )

    sections_for_selected_class = (
        list(selected_class.sections.all().order_by('name')) if selected_class else []
    )

    return render(request, 'students/bulk_edit.html', {
        'sessions': sessions,
        'selected_session': selected_session,
        'classes': classes,
        'selected_class': selected_class,
        'sections': sections_for_selected_class,
        'selected_section': selected_section,
        'group_filter': group_filter,
        'search_query': search_query,
        'enrollments': enrollments,
        'columns_config': BULK_EDIT_COLUMNS,
        'active_columns': active_columns,
        'active_columns_set': set(active_columns),
        'class_sections_json': json.dumps(class_sections_map),
        'fourth_subjects_json': json.dumps(get_fourth_subjects_payload(school)),
        'blood_groups': Student.BLOOD_GROUPS,
        'religions': Student.RELIGION_CHOICES,
        'privileges': Student.PRIVILEGE_CHOICES,
        'group_choices': StudentEnrollment.GROUP_CHOICES,
    })


@login_required
@admin_required
def generate_student_accounts(request):
    """
    1-Click Bulk Account Generator:
    Creates student portal login accounts for all active students who currently lack one.
    """
    school = getattr(request, 'school', None)
    created_count = bulk_create_student_accounts(default_password='student123', school=school)
    if created_count > 0:
        messages.success(
            request,
            f"Successfully generated {created_count} student portal accounts! Default password is 'student123'."
        )
    else:
        messages.info(request, "All active students already have active portal login accounts.")
    return redirect('student_list')


@login_required
@admin_required
def export_student_credentials_csv(request):
    """
    Exports a clean CSV table with student credentials for distribution to parents/students:
    Admission Number, Student Name, Class, Section, Roll Number, Username, Default Password.
    """
    school = getattr(request, 'school', None)
    current_session = AcademicSession.objects.filter(get_tenant_school_filter(school), is_current=True).first()
    enrollment_qs = StudentEnrollment.objects.filter(get_tenant_school_filter(school, prefix='student__')).select_related(
        'student', 'class_level', 'section', 'student__user'
    ).filter(student__is_active=True)
    if current_session:
        enrollment_qs = enrollment_qs.filter(session=current_session)
    enrollment_qs = enrollment_qs.order_by('class_level__numeric_order', 'section__name', 'roll_number')

    response = HttpResponse(content_type='text/csv')
    response['Content-Disposition'] = 'attachment; filename="student_portal_logins.csv"'
    writer = csv.writer(response)
    writer.writerow([
        'Admission Number',
        'Student Name',
        'Class',
        'Section',
        'Roll Number',
        'Portal Username',
        'Default Password',
        'Account Status',
    ])

    for enr in enrollment_qs:
        std = enr.student
        has_acc = bool(std.user)
        uname = std.user.username if has_acc else clean_student_username(std.admission_number, std.id)
        pwd_display = std.user.initial_password if (has_acc and std.user.initial_password) else ('(Private Password)' if has_acc else '(Pending Account)')
        writer.writerow([
            std.admission_number,
            std.full_name,
            enr.class_level.name,
            enr.section.name if enr.section else '-',
            enr.roll_number,
            uname,
            pwd_display,
            'Active' if has_acc else 'Pending Creation',
        ])

    return response


@login_required
@admin_required
def reset_student_account(request, student_id):
    """
    Allows administrator to create, update credentials (username/password/active status),
    or quick-reset a single student's portal account with a fresh random password.
    """
    from accounts.utils import generate_random_password
    school = getattr(request, 'school', None)
    student = get_object_or_404(Student.objects.filter(get_tenant_school_filter(school)), id=student_id)
    user, created, initial_pwd = create_or_link_student_account(student)

    if request.method == 'POST':
        custom_username = request.POST.get('username', '').strip().lower()
        custom_password = request.POST.get('password', '').strip()
        is_active_val = request.POST.get('is_active') == 'on'

        # Update username if provided and changed
        if custom_username and custom_username != user.username:
            conflict = User.objects.filter(username__iexact=custom_username).exclude(id=user.id).exists()
            if conflict:
                messages.error(request, f"Username '{custom_username}' is already in use by another account.")
                return redirect('student_detail', student_id=student.id)
            user.username = custom_username

        # Update password if provided
        if custom_password:
            if len(custom_password) < 4:
                messages.error(request, "Password must be at least 4 characters long.")
                return redirect('student_detail', student_id=student.id)
            user.set_password(custom_password)
            user.initial_password = custom_password
            user.must_change_password = True
            messages.success(request, f"Login credentials updated for {student.full_name}! Password set to '{custom_password}'.")
        else:
            messages.success(request, f"Account settings updated for {student.full_name}.")

        user.is_active = is_active_val
        user.save()
        return redirect('student_detail', student_id=student.id)

    # If GET, perform 1-click reset to a new random password
    if not created and user:
        new_pwd = generate_random_password()
        user.set_password(new_pwd)
        user.initial_password = new_pwd
        user.must_change_password = True
        user.is_active = True
        user.save()
        messages.success(request, f"Password for {student.full_name} (@{user.username}) has been reset! New Password: '{new_pwd}'")
    else:
        messages.success(request, f"Portal account created for {student.full_name}! Username: '@{user.username}', Temporary Password: '{initial_pwd}'.")
    return redirect('student_detail', student_id=student.id)



