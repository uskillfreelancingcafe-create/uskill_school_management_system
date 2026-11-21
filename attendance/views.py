import csv
from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.db import transaction
from django.http import HttpResponse
from django.utils import timezone
from .models import StudentAttendance, StaffAttendance
from .forms import StudentAttendanceFilterForm, StudentAttendanceReportFilterForm, StaffAttendanceFilterForm
from students.models import StudentEnrollment
from staff.models import StaffProfile
from academics.models import ClassLevel, Section
from core.models import AcademicSession

@login_required
def student_attendance(request):
    form = StudentAttendanceFilterForm(request.GET or None)
    student_rows = []
    selected_date = None
    session = None
    class_level = None
    section = None

    if form.is_valid():
        selected_date = form.cleaned_data['date']
        session = form.cleaned_data['session']
        class_level = form.cleaned_data['class_level']
        section = form.cleaned_data['section']

        enrollments = StudentEnrollment.objects.filter(
            session=session,
            class_level=class_level,
            section=section
        ).select_related('student').order_by('roll_number')

        # Handle POST: Save attendance in bulk
        if request.method == 'POST':
            with transaction.atomic():
                for enr in enrollments:
                    student_id = enr.student.id
                    status = request.POST.get(f'status_{student_id}', 'PRESENT')
                    note = request.POST.get(f'note_{student_id}', '').strip()

                    StudentAttendance.objects.update_or_create(
                        student=enr.student,
                        date=selected_date,
                        defaults={
                            'session': session,
                            'class_level': class_level,
                            'section': section,
                            'status': status,
                            'note': note,
                            'marked_by': request.user,
                        }
                    )

            messages.success(request, f"Attendance saved successfully for {class_level.name} - Section {section.name} on {selected_date}!")
            return redirect(f"{request.path}?date={selected_date}&session={session.id}&class_level={class_level.id}&section={section.id}")

        # Existing attendance records for this date
        existing_records = {
            a.student_id: a for a in StudentAttendance.objects.filter(
                date=selected_date,
                session=session,
                class_level=class_level,
                section=section
            )
        }

        for enr in enrollments:
            rec = existing_records.get(enr.student.id)
            student_rows.append({
                'enrollment': enr,
                'student': enr.student,
                'status': rec.status if rec else 'PRESENT',
                'note': rec.note if rec else '',
            })

    context = {
        'form': form,
        'student_rows': student_rows,
        'selected_date': selected_date,
        'class_level': class_level,
        'section': section,
        'session': session,
    }
    return render(request, 'attendance/student_attendance.html', context)


@login_required
def student_attendance_report(request):
    form = StudentAttendanceReportFilterForm(request.GET or None)
    summary_rows = []
    class_level = None
    section = None
    session = None

    if form.is_valid():
        session = form.cleaned_data['session']
        class_level = form.cleaned_data['class_level']
        section = form.cleaned_data['section']

        enrollments = StudentEnrollment.objects.filter(
            session=session,
            class_level=class_level,
            section=section
        ).select_related('student').order_by('roll_number')

        for enr in enrollments:
            records = StudentAttendance.objects.filter(
                student=enr.student,
                session=session,
                class_level=class_level,
                section=section
            )
            total_days = records.count()
            present_days = records.filter(status='PRESENT').count()
            absent_days = records.filter(status='ABSENT').count()
            late_days = records.filter(status='LATE').count()
            excused_days = records.filter(status='EXCUSED').count()

            percentage = round((present_days / total_days * 100), 1) if total_days > 0 else 0.0

            summary_rows.append({
                'enrollment': enr,
                'student': enr.student,
                'total_days': total_days,
                'present_days': present_days,
                'absent_days': absent_days,
                'late_days': late_days,
                'excused_days': excused_days,
                'percentage': percentage,
            })

    context = {
        'form': form,
        'summary_rows': summary_rows,
        'class_level': class_level,
        'section': section,
        'session': session,
    }
    return render(request, 'attendance/student_attendance_report.html', context)


@login_required
def staff_attendance(request):
    form = StaffAttendanceFilterForm(request.GET or None)
    staff_rows = []
    selected_date = timezone.now().date()
    department = None

    if form.is_valid():
        selected_date = form.cleaned_data['date']
        department = form.cleaned_data['department']

    staff_queryset = StaffProfile.objects.filter(is_active=True).select_related('user', 'department', 'designation').order_by('employee_id')
    if department:
        staff_queryset = staff_queryset.filter(department=department)

    # Handle POST
    if request.method == 'POST':
        with transaction.atomic():
            for staff_member in staff_queryset:
                status = request.POST.get(f'status_{staff_member.id}', 'PRESENT')
                note = request.POST.get(f'note_{staff_member.id}', '').strip()

                StaffAttendance.objects.update_or_create(
                    staff=staff_member,
                    date=selected_date,
                    defaults={
                        'status': status,
                        'note': note,
                        'marked_by': request.user,
                    }
                )

        messages.success(request, f"Staff attendance saved successfully for {selected_date}!")
        dept_param = f"&department={department.id}" if department else ""
        return redirect(f"{request.path}?date={selected_date}{dept_param}")

    existing_records = {
        a.staff_id: a for a in StaffAttendance.objects.filter(date=selected_date)
    }

    for staff_member in staff_queryset:
        rec = existing_records.get(staff_member.id)
        staff_rows.append({
            'staff': staff_member,
            'status': rec.status if rec else 'PRESENT',
            'note': rec.note if rec else '',
        })

    context = {
        'form': form,
        'staff_rows': staff_rows,
        'selected_date': selected_date,
        'department': department,
    }
    return render(request, 'attendance/staff_attendance.html', context)


@login_required
def export_attendance_csv(request):
    session_id = request.GET.get('session')
    class_id = request.GET.get('class_level')
    section_id = request.GET.get('section')

    if not (session_id and class_id and section_id):
        messages.error(request, "Please select Session, Class, and Section.")
        return redirect('student_attendance_report')

    session = get_object_or_404(AcademicSession, id=session_id)
    class_level = get_object_or_404(ClassLevel, id=class_id)
    section = get_object_or_404(Section, id=section_id)

    enrollments = StudentEnrollment.objects.filter(
        session=session, class_level=class_level, section=section
    ).select_related('student').order_by('roll_number')

    response = HttpResponse(content_type='text/csv')
    safe_name = f"attendance_{class_level.name}_{section.name}_{session.name}".replace(' ', '_')
    response['Content-Disposition'] = f'attachment; filename="{safe_name}.csv"'

    writer = csv.writer(response)
    writer.writerow([
        'Roll', 'Student Name', 'Admission No', 'Total Days Recorded',
        'Days Present', 'Days Absent', 'Days Late', 'Days Excused', 'Attendance Rate'
    ])

    for enr in enrollments:
        records = StudentAttendance.objects.filter(
            student=enr.student, session=session, class_level=class_level, section=section
        )
        tot = records.count()
        p = records.filter(status='PRESENT').count()
        a = records.filter(status='ABSENT').count()
        l = records.filter(status='LATE').count()
        e = records.filter(status='EXCUSED').count()
        pct = round((p / tot * 100), 1) if tot > 0 else 0.0

        writer.writerow([
            enr.roll_number,
            enr.student.full_name,
            enr.student.admission_number,
            tot, p, a, l, e, f"{pct}%"
        ])

    return response

