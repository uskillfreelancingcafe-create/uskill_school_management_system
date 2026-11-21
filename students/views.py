import csv
from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.db import transaction
from django.http import HttpResponse
from .models import Student, StudentEnrollment
from .forms import StudentAdmissionForm
from academics.models import ClassLevel, ClassPeriod, TimetableEntry, Section
from core.models import AcademicSession, SchoolSetting
from accounts.decorators import teacher_required
from .id_card_generator import generate_single_id_card_pdf, generate_bulk_id_cards_pdf, get_student_qr_svg
from examinations.models import StudentMark
from finance.models import FeeInvoice

@login_required
def student_list(request):
    query = request.GET.get('q', '')
    class_filter = request.GET.get('class_level', '')
    session_filter = request.GET.get('session', '')

    sessions = AcademicSession.objects.all().order_by('-start_date')
    current_session = AcademicSession.objects.filter(is_current=True).first()

    selected_session = None
    if session_filter and session_filter.isdigit():
        selected_session = AcademicSession.objects.filter(id=int(session_filter)).first()
    elif not session_filter and current_session:
        selected_session = current_session

    enrollments = StudentEnrollment.objects.select_related('student', 'class_level', 'section', 'session')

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

    classes = ClassLevel.objects.all()
    for cl in classes:
        cl.is_selected = (cl.id == selected_class_id)

    context = {
        'enrollments': enrollments,
        'classes': classes,
        'sessions': sessions,
        'selected_session': selected_session,
        'current_session': current_session,
        'query': query,
        'class_filter': class_filter,
    }
    return render(request, 'students/student_list.html', context)


@login_required
def student_admission(request):
    if request.method == 'POST':
        form = StudentAdmissionForm(request.POST, request.FILES)
        if form.is_valid():
            try:
                with transaction.atomic():
                    # 1. Save Student profile
                    student = form.save()

                    # 2. Save Enrollment record
                    StudentEnrollment.objects.create(
                        student=student,
                        session=form.cleaned_data['session'],
                        class_level=form.cleaned_data['class_level'],
                        section=form.cleaned_data['section'],
                        roll_number=form.cleaned_data['roll_number']
                    )

                messages.success(request, f"Student {student.full_name} admitted successfully!")
                return redirect('student_detail', student_id=student.id)
            except Exception as e:
                messages.error(request, f"Error saving enrollment: {str(e)}")
    else:
        form = StudentAdmissionForm()

    return render(request, 'students/student_admission.html', {'form': form})


@login_required
def student_detail(request, student_id):
    student = get_object_or_404(Student, id=student_id)
    enrollments = student.enrollments.select_related('session', 'class_level', 'section').order_by('-session__start_date')

    # Latest enrollment (most recent academic year)
    latest_enrollment = enrollments.first()

    # Active academic session enrollment (if any)
    current_session = AcademicSession.objects.filter(is_current=True).first()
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

    context = {
        'student': student,
        'enrollments': enrollments,
        'latest_enrollment': latest_enrollment,
        'active_session_enrollment': active_session_enrollment,
        'current_enrollment': current_enrollment,
        'invoices': invoices,
        'marks': marks,
        'exams_data': exams_data,
        'attendance_records': attendance_records,
        'attendance_rate': attendance_rate,
        'qr_svg': qr_svg,
    }
    return render(request, 'students/student_detail.html', context)


@login_required
def student_portal(request):
    student = None
    is_preview = False
    all_students = []

    if hasattr(request.user, 'student_profile') and request.user.student_profile:
        student = request.user.student_profile
    elif request.user.is_school_admin or request.user.is_teacher:
        is_preview = True
        all_students = Student.objects.all().order_by('first_name', 'last_name')
        student_id = request.GET.get('student_id')
        if student_id:
            student = get_object_or_404(Student, id=student_id)
        else:
            student = all_students.first()

    if not student:
        messages.warning(request, "No student profile is linked to this account.")
        if getattr(request.user, 'is_student', False) or getattr(request.user, 'is_parent', False):
            return render(request, 'students/no_profile.html')
        return redirect('dashboard')

    enrollments = student.enrollments.select_related('session', 'class_level', 'section')
    current_enrollment = enrollments.filter(session__is_current=True).first() or enrollments.first()

    invoices = student.invoices.all().order_by('-due_date')
    total_invoiced = sum(inv.total_amount for inv in invoices)
    total_paid = sum(inv.total_paid for inv in invoices)
    total_due = total_invoiced - total_paid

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

    # Class Timetable Matrix for this student's class and section
    timetable_matrix = []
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
        'marks': marks,
        'exams_data': exams_data,
        'attendance_rate': attendance_rate,
        'attendance_records': attendance_records,
        'timetable_matrix': timetable_matrix,
        'timetable_periods': timetable_periods,
        'qr_svg': get_student_qr_svg(student.admission_number, size=110),
    }
    return render(request, 'students/student_portal.html', context)


@login_required
def export_students_csv(request):
    response = HttpResponse(content_type='text/csv')
    response['Content-Disposition'] = 'attachment; filename="student_directory.csv"'

    writer = csv.writer(response)
    writer.writerow([
        'Admission No', 'Full Name', 'Class Level', 'Section', 'Roll No',
        'Gender', 'Date of Birth', 'Blood Group', 'Parent Name', 'Parent Phone',
        'Parent Email', 'Address', 'Status'
    ])

    enrollments = StudentEnrollment.objects.select_related('student', 'class_level', 'section', 'session')
    class_id = request.GET.get('class_level')
    if class_id:
        enrollments = enrollments.filter(class_level_id=class_id)

    for enr in enrollments:
        st = enr.student
        writer.writerow([
            st.admission_number,
            st.full_name,
            enr.class_level.name if enr.class_level else '',
            enr.section.name if enr.section else '',
            enr.roll_number,
            st.get_gender_display(),
            st.date_of_birth,
            st.blood_group or '',
            st.parent_name,
            st.parent_phone,
            st.parent_email or '',
            st.address.replace('\n', ' ') if st.address else '',
            'Active' if st.is_active else 'Inactive',
        ])

    return response


@login_required
def student_id_card_pdf(request, student_id):
    student = get_object_or_404(Student, id=student_id)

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
        session = AcademicSession.objects.filter(id=int(session_id)).first()

    school = SchoolSetting.objects.first()
    if not school:
        school = SchoolSetting(
            school_name="EduManage International School",
            school_motto="Excellence in Education",
            phone="+1 (555) 019-2834"
        )
    pdf_content = generate_single_id_card_pdf(student, session=session, school=school)

    response = HttpResponse(pdf_content, content_type='application/pdf')
    filename = f"student_id_{student.admission_number}.pdf"
    response['Content-Disposition'] = f'inline; filename="{filename}"'
    return response


@teacher_required
def bulk_id_cards_view(request):
    sessions = AcademicSession.objects.all().order_by('-start_date')
    classes = ClassLevel.objects.all().order_by('numeric_order')

    session_id = request.GET.get('session')
    if session_id and session_id.isdigit():
        selected_session = AcademicSession.objects.filter(id=int(session_id)).first()
    else:
        selected_session = AcademicSession.objects.filter(is_current=True).first() or sessions.first()

    class_id = request.GET.get('class_level')
    selected_class = None
    sections = []
    if class_id and class_id.isdigit():
        selected_class = ClassLevel.objects.filter(id=int(class_id)).first()
        if selected_class:
            sections = selected_class.sections.all().order_by('name')

    section_id = request.GET.get('section')
    selected_section = None
    if section_id and section_id.isdigit():
        selected_section = Section.objects.filter(id=int(section_id)).first()

    enrollments = StudentEnrollment.objects.select_related('student', 'class_level', 'section', 'session')
    if selected_session:
        enrollments = enrollments.filter(session=selected_session)
    if selected_class:
        enrollments = enrollments.filter(class_level=selected_class)
    if selected_section:
        enrollments = enrollments.filter(section=selected_section)

    enrollments = enrollments.filter(student__is_active=True).order_by(
        'class_level__numeric_order', 'section__name', 'roll_number'
    )

    school = SchoolSetting.objects.first()
    if not school:
        school = SchoolSetting(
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
        'school': school,
    }
    return render(request, 'students/bulk_id_cards.html', context)


@teacher_required
def bulk_id_cards_pdf(request):
    session_id = request.GET.get('session')
    class_id = request.GET.get('class_level')
    section_id = request.GET.get('section')

    session = None
    if session_id and session_id.isdigit():
        session = AcademicSession.objects.filter(id=int(session_id)).first()
    if not session:
        session = AcademicSession.objects.filter(is_current=True).first()

    enrollments = StudentEnrollment.objects.select_related('student', 'class_level', 'section', 'session')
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

    school = SchoolSetting.objects.first()
    if not school:
        school = SchoolSetting(
            school_name="EduManage International School",
            school_motto="Excellence in Education",
            phone="+1 (555) 019-2834"
        )
    pdf_content = generate_bulk_id_cards_pdf(enrollments, session=session, school=school)

    response = HttpResponse(pdf_content, content_type='application/pdf')
    class_label = "all"
    if class_id:
        target_cl = ClassLevel.objects.filter(id=int(class_id)).first()
        if target_cl:
            class_label = target_cl.name.replace(' ', '_')
    response['Content-Disposition'] = f'inline; filename="id_cards_sheet_{class_label}.pdf"'
    return response

