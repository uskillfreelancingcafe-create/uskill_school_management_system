import csv
import json
from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth.decorators import login_required
from django.views.decorators.http import require_POST
from django.contrib import messages
from django.db import transaction
from django.http import HttpResponse, JsonResponse
from django.utils import timezone
from core.models import get_tenant_school_filter, AcademicSession, SchoolSetting
from .models import StudentAttendance, StaffAttendance
from .forms import StudentAttendanceFilterForm, StudentAttendanceReportFilterForm, StaffAttendanceFilterForm
from students.models import Student, StudentEnrollment
from staff.models import StaffProfile
from academics.models import ClassLevel, Section
from academics.utils import get_class_sections_map
from accounts.decorators import teacher_required, admin_required

@login_required
@teacher_required
def student_attendance(request):
    school = getattr(request, 'school', None)
    has_filter_submission = any(k for k in request.GET.keys() if k not in ('tab', 'public', 'school_view'))
    form = StudentAttendanceFilterForm(request.GET if has_filter_submission else None, school=school)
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
            get_tenant_school_filter(school, prefix='student__'),
            session=session,
            class_level=class_level,
            section=section
        ).select_related('student').order_by('roll_number')

        # Handle POST: Save attendance in bulk
        if request.method == 'POST':
            absent_marked = 0
            with transaction.atomic():
                for enr in enrollments:
                    student_id = enr.student.id
                    status = request.POST.get(f'status_{student_id}', 'PRESENT')
                    note = request.POST.get(f'note_{student_id}', '').strip()
                    if status == 'ABSENT':
                        absent_marked += 1

                    rec, _ = StudentAttendance.objects.update_or_create(
                        student=enr.student,
                        date=selected_date,
                        defaults={
                            'school': school,
                            'session': session,
                            'class_level': class_level,
                            'section': section,
                            'status': status,
                            'note': note,
                            'marked_by': request.user,
                        }
                    )
                    if school and not rec.school_id:
                        rec.school = school
                        rec.save()

            from finance.services import get_class_absence_fine_rate
            fine_rate = get_class_absence_fine_rate(class_level)
            fine_msg = ""
            if absent_marked > 0 and fine_rate > 0:
                fine_msg = f" Absence fine of ৳{fine_rate:,.2f}/day ({class_level.name}) applied to {absent_marked} absent student(s)' dues."

            messages.success(request, f"Attendance saved successfully for {class_level.name} - Section {section.name} on {selected_date}!{fine_msg}")
            return redirect(f"{request.path}?date={selected_date}&session={session.id}&class_level={class_level.id}&section={section.id}")

        # Existing attendance records for this date
        existing_records = {
            a.student_id: a for a in StudentAttendance.objects.filter(
                get_tenant_school_filter(school),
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
        'class_sections_json': json.dumps(get_class_sections_map(school)),
    }
    return render(request, 'attendance/student_attendance.html', context)


@login_required
@teacher_required
def student_attendance_report(request):
    school = getattr(request, 'school', None)
    has_filter_submission = any(k for k in request.GET.keys() if k not in ('tab', 'public', 'school_view'))
    form = StudentAttendanceReportFilterForm(request.GET if has_filter_submission else None, school=school)
    summary_rows = []
    class_level = None
    section = None
    session = None

    if form.is_valid():
        session = form.cleaned_data['session']
        class_level = form.cleaned_data['class_level']
        section = form.cleaned_data['section']

        enrollments = StudentEnrollment.objects.filter(
            get_tenant_school_filter(school, prefix='student__'),
            session=session,
            class_level=class_level,
            section=section
        ).select_related('student').order_by('roll_number')

        for enr in enrollments:
            records = StudentAttendance.objects.filter(
                get_tenant_school_filter(school),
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
        'class_sections_json': json.dumps(get_class_sections_map(school)),
    }
    return render(request, 'attendance/student_attendance_report.html', context)


@login_required
@admin_required
def staff_attendance(request):
    school = getattr(request, 'school', None)
    has_filter_submission = any(k for k in request.GET.keys() if k not in ('tab', 'public', 'school_view'))
    form = StaffAttendanceFilterForm(request.GET if has_filter_submission else None, school=school)
    staff_rows = []
    selected_date = timezone.now().date()
    department = None

    if form.is_valid():
        selected_date = form.cleaned_data['date']
        department = form.cleaned_data['department']

    staff_queryset = StaffProfile.objects.filter(get_tenant_school_filter(school), is_active=True).select_related('user', 'department', 'designation').order_by('employee_id')
    if department:
        staff_queryset = staff_queryset.filter(department=department)

    # Handle POST
    if request.method == 'POST':
        with transaction.atomic():
            for staff_member in staff_queryset:
                status = request.POST.get(f'status_{staff_member.id}', 'PRESENT')
                note = request.POST.get(f'note_{staff_member.id}', '').strip()

                rec, _ = StaffAttendance.objects.update_or_create(
                    staff=staff_member,
                    date=selected_date,
                    defaults={
                        'school': school,
                        'status': status,
                        'note': note,
                        'marked_by': request.user,
                    }
                )
                if school and not rec.school_id:
                    rec.school = school
                    rec.save()

        messages.success(request, f"Staff attendance saved successfully for {selected_date}!")
        dept_param = f"&department={department.id}" if department else ""
        return redirect(f"{request.path}?date={selected_date}{dept_param}")

    existing_records = {
        a.staff_id: a for a in StaffAttendance.objects.filter(get_tenant_school_filter(school), date=selected_date)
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
@teacher_required
def export_attendance_csv(request):
    school = getattr(request, 'school', None)
    session_id = request.GET.get('session')
    class_id = request.GET.get('class_level')
    section_id = request.GET.get('section')

    if not (session_id and class_id and section_id):
        messages.error(request, "Please select Session, Class, and Section.")
        return redirect('student_attendance_report')

    session = get_object_or_404(AcademicSession, get_tenant_school_filter(school), id=session_id)
    class_level = get_object_or_404(ClassLevel, get_tenant_school_filter(school), id=class_id)
    section = get_object_or_404(Section, id=section_id)

    enrollments = StudentEnrollment.objects.filter(
        get_tenant_school_filter(school, prefix='student__'),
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
            get_tenant_school_filter(school),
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


def get_today_attendance_stats(session, target_date, school=None):
    """Calculates attendance summary for the given session and date."""
    if not session:
        return {}
    total_enrolled = StudentEnrollment.objects.filter(get_tenant_school_filter(school, prefix='student__'), session=session, student__is_active=True).count()
    records = StudentAttendance.objects.filter(get_tenant_school_filter(school), session=session, date=target_date)
    present_count = records.filter(status='PRESENT').count()
    late_count = records.filter(status='LATE').count()
    absent_count = records.filter(status='ABSENT').count()
    excused_count = records.filter(status='EXCUSED').count()
    total_marked = records.count()
    pending_count = max(0, total_enrolled - total_marked)
    pct = round(((present_count + late_count) / total_enrolled * 100), 1) if total_enrolled > 0 else 0.0

    return {
        'total_enrolled': total_enrolled,
        'present_count': present_count,
        'late_count': late_count,
        'absent_count': absent_count,
        'excused_count': excused_count,
        'total_marked': total_marked,
        'pending_count': pending_count,
        'attendance_percentage': pct,
    }


@teacher_required
def attendance_scanner(request):
    """
    Attendance Scanning Station interface.
    Accepts QR codes and barcodes from webcams, phone cameras, or USB 2D scanners.
    """
    school = getattr(request, 'school', None)
    current_session = AcademicSession.objects.filter(get_tenant_school_filter(school), is_current=True).first()
    if not current_session:
        current_session = AcademicSession.objects.filter(get_tenant_school_filter(school)).order_by('-start_date').first()

    today = timezone.localdate()
    stats = get_today_attendance_stats(current_session, today, school=school) if current_session else {}

    # Recent scans stream for today (latest 15)
    recent_records = StudentAttendance.objects.filter(
        get_tenant_school_filter(school),
        date=today
    ).select_related(
        'student', 'class_level', 'section'
    ).order_by('-created_at', '-id')[:15]

    school_setting = SchoolSetting.objects.filter(get_tenant_school_filter(school)).first()

    context = {
        'current_session': current_session,
        'today': today,
        'stats': stats,
        'recent_records': recent_records,
        'school': school_setting,
    }
    return render(request, 'attendance/attendance_scanner.html', context)


@teacher_required
@require_POST
def attendance_scan_api(request):
    """
    Processes real-time QR / Barcode scans for attendance logging.
    Expects POST with JSON or form payload:
    - code: student admission number or encoded token
    - status: 'PRESENT' (default) or 'LATE'
    """
    school = getattr(request, 'school', None)
    try:
        data = json.loads(request.body)
    except Exception:
        data = request.POST

    raw_code = str(data.get('code', '')).strip()
    status_choice = data.get('status', 'PRESENT').strip().upper()
    if status_choice not in ['PRESENT', 'LATE']:
        status_choice = 'PRESENT'

    if not raw_code:
        return JsonResponse({'success': False, 'error': 'No barcode or QR code data detected.'}, status=400)

    # Clean code: if QR payload is JSON or prefixed
    code = raw_code
    if code.startswith('{') and code.endswith('}'):
        try:
            parsed = json.loads(code)
            code = parsed.get('admission_number') or parsed.get('adm') or code
        except Exception:
            pass
    elif ':' in code and (code.startswith('SMS:') or code.startswith('ATT:')):
        code = code.split(':', 1)[1].strip()

    # Find student by admission number
    student = Student.objects.filter(get_tenant_school_filter(school), admission_number__iexact=code).first()
    if not student and code.isdigit():
        student = Student.objects.filter(get_tenant_school_filter(school), id=int(code)).first()

    if not student:
        return JsonResponse({
            'success': False,
            'error': f"Unrecognized ID: No student matching '{code}' exists in the database."
        }, status=404)

    if not student.is_active:
        return JsonResponse({
            'success': False,
            'error': f"Inactive Student: {student.full_name} is marked inactive or withdrawn."
        }, status=403)

    # Determine current session & enrollment
    current_session = AcademicSession.objects.filter(get_tenant_school_filter(school), is_current=True).first()
    if not current_session:
        current_session = AcademicSession.objects.filter(get_tenant_school_filter(school)).order_by('-start_date').first()

    enrollment = StudentEnrollment.objects.filter(
        student=student,
        session=current_session
    ).select_related('class_level', 'section', 'session').first()

    if not enrollment:
        enrollment = student.enrollments.select_related('class_level', 'section', 'session').order_by('-session__start_date').first()

    if not enrollment:
        return JsonResponse({
            'success': False,
            'error': f"Enrollment Missing: {student.full_name} is not enrolled in any active class."
        }, status=400)

    today = timezone.localdate()
    existing = StudentAttendance.objects.filter(get_tenant_school_filter(school), student=student, date=today).first()

    if existing:
        if existing.status == status_choice:
            time_str = existing.created_at.strftime("%I:%M %p")
            stats = get_today_attendance_stats(current_session, today, school=school) if current_session else {}
            return JsonResponse({
                'success': True,
                'already_marked': True,
                'message': f"{student.full_name} was already marked {existing.get_status_display()} today at {time_str}.",
                'student': {
                    'id': student.id,
                    'name': student.full_name,
                    'admission_number': student.admission_number,
                    'class_name': f"{enrollment.class_level.name} - {enrollment.section.name}",
                    'roll_number': enrollment.roll_number,
                    'gender': student.get_gender_display(),
                    'blood_group': student.blood_group or "N/A",
                    'photo_url': student.photo.url if (student.photo and hasattr(student.photo, 'url')) else None,
                },
                'record': {
                    'status': existing.status,
                    'status_display': existing.get_status_display(),
                    'time': time_str,
                },
                'stats': stats,
            })
        else:
            existing.status = status_choice
            existing.marked_by = request.user
            existing.note = f"Updated via scanner ({status_choice})"
            existing.save()
            record = existing
            action_note = f"Status updated to {status_choice}!"
    else:
        record = StudentAttendance.objects.create(
            school=school,
            student=student,
            session=enrollment.session,
            class_level=enrollment.class_level,
            section=enrollment.section,
            date=today,
            status=status_choice,
            note="Marked via Attendance Scanner",
            marked_by=request.user,
        )
        action_note = "Check-in logged!"

    stats = get_today_attendance_stats(current_session, today, school=school) if current_session else {}
    time_str = record.created_at.strftime("%I:%M %p")

    return JsonResponse({
        'success': True,
        'already_marked': False,
        'message': f"{action_note} {student.full_name} ({enrollment.class_level.name} - {enrollment.section.name})",
        'student': {
            'id': student.id,
            'name': student.full_name,
            'admission_number': student.admission_number,
            'class_name': f"{enrollment.class_level.name} - {enrollment.section.name}",
            'roll_number': enrollment.roll_number,
            'gender': student.get_gender_display(),
            'blood_group': student.blood_group or "N/A",
            'photo_url': student.photo.url if (student.photo and hasattr(student.photo, 'url')) else None,
        },
        'record': {
            'status': record.status,
            'status_display': record.get_status_display(),
            'time': time_str,
        },
        'stats': stats,
    })
