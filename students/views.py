import csv
from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.db import transaction
from django.http import HttpResponse
from .models import Student, StudentEnrollment
from .forms import StudentAdmissionForm
from academics.models import ClassLevel, ClassPeriod, TimetableEntry
from core.models import AcademicSession
from examinations.models import StudentMark
from finance.models import FeeInvoice

@login_required
def student_list(request):
    query = request.GET.get('q', '')
    class_filter = request.GET.get('class_level', '')

    enrollments = StudentEnrollment.objects.select_related('student', 'class_level', 'section', 'session')

    # Filter by current session by default if available
    current_session = AcademicSession.objects.filter(is_current=True).first()
    if current_session:
        enrollments = enrollments.filter(session=current_session)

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
    # Mark which class is selected in Python (no template operator needed!)
    for cl in classes:
        cl.is_selected = (cl.id == selected_class_id)

    context = {
        'enrollments': enrollments,
        'classes': classes,
        'query': query,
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
    enrollments = student.enrollments.select_related('session', 'class_level', 'section')
    current_enrollment = enrollments.filter(session__is_current=True).first() or enrollments.first()

    # Fee history
    invoices = student.invoices.all().order_by('-due_date')
    
    # Exam marks history
    marks = StudentMark.objects.filter(student=student).select_related('exam_subject__exam', 'exam_subject__subject')

    # Attendance history
    all_attendance = student.attendance_records.all()
    total_att = all_attendance.count()
    present_att = all_attendance.filter(status='PRESENT').count()
    attendance_rate = round((present_att / total_att * 100), 1) if total_att > 0 else 0.0
    attendance_records = all_attendance.order_by('-date')[:30]

    context = {
        'student': student,
        'enrollments': enrollments,
        'current_enrollment': current_enrollment,
        'invoices': invoices,
        'marks': marks,
        'attendance_records': attendance_records,
        'attendance_rate': attendance_rate,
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

