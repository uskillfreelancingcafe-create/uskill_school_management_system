import csv
from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.db import transaction
from django.http import HttpResponse
from .models import Exam, ExamSubject, StudentMark, GradeScale
from .forms import MarksFilterForm, TabulationFilterForm
from .pdf_generator import generate_report_card_pdf
from students.models import StudentEnrollment, Student
from academics.models import ClassLevel, Section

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
def marks_entry(request):
    exam_id = request.GET.get('exam')
    class_id = request.GET.get('class_level')
    section_id = request.GET.get('section')
    subject_id = request.GET.get('subject')

    form = MarksFilterForm(request.GET or None)
    student_rows = []
    exam_subject = None

    if form.is_valid():
        exam = form.cleaned_data['exam']
        class_level = form.cleaned_data['class_level']
        section = form.cleaned_data['section']
        subject = form.cleaned_data['subject']

        # Get or create the ExamSubject configuration
        exam_subject, _ = ExamSubject.objects.get_or_create(
            exam=exam,
            class_level=class_level,
            subject=subject,
            defaults={'full_marks': 100.00, 'pass_marks': 33.00}
        )

        # Handle POST: Save marks in bulk
        if request.method == 'POST':
            with transaction.atomic():
                for key, val in request.POST.items():
                    if key.startswith('marks_'):
                        student_id = key.split('_')[1]
                        student = get_object_or_404(Student, id=student_id)
                        
                        is_absent = f"absent_{student_id}" in request.POST
                        remarks = request.POST.get(f"remarks_{student_id}", "").strip()
                        
                        try:
                            marks_obtained = float(val) if val and not is_absent else 0.00
                        except ValueError:
                            marks_obtained = 0.00

                        StudentMark.objects.update_or_create(
                            exam_subject=exam_subject,
                            student=student,
                            defaults={
                                'marks_obtained': marks_obtained,
                                'is_absent': is_absent,
                                'remarks': remarks,
                            }
                        )

            messages.success(request, f"Marks successfully saved for {subject.name} ({class_level.name} - {section.name})!")
            return redirect(f"{request.path}?exam={exam.id}&class_level={class_level.id}&section={section.id}&subject={subject.id}")

        # Fetch enrolled students for this session and section
        enrollments = StudentEnrollment.objects.filter(
            session=exam.session,
            class_level=class_level,
            section=section
        ).select_related('student').order_by('roll_number')

        # Existing marks dictionary for fast lookup: {student_id: StudentMark}
        existing_marks = {
            m.student_id: m for m in StudentMark.objects.filter(exam_subject=exam_subject)
        }

        for enr in enrollments:
            m = existing_marks.get(enr.student.id)
            student_rows.append({
                'student': enr.student,
                'roll_number': enr.roll_number,
                'marks_obtained': m.marks_obtained if m else '',
                'is_absent': m.is_absent if m else False,
                'remarks': m.remarks if m else '',
                'grade': m.get_grade() if m else '-',
            })

    context = {
        'form': form,
        'student_rows': student_rows,
        'exam_subject': exam_subject,
    }
    return render(request, 'examinations/marks_entry.html', context)


@login_required
def report_card(request, student_id, exam_id):
    student = get_object_or_404(Student, id=student_id)
    exam = get_object_or_404(Exam, id=exam_id)

    enrollment = StudentEnrollment.objects.filter(
        student=student,
        session=exam.session
    ).select_related('class_level', 'section', 'session').first()

    marks = StudentMark.objects.filter(
        student=student,
        exam_subject__exam=exam
    ).select_related('exam_subject__subject', 'exam_subject__class_level').order_by('exam_subject__subject__name')

    total_obtained = sum(m.marks_obtained for m in marks if not m.is_absent)
    total_full = sum(m.exam_subject.full_marks for m in marks)
    total_pass = sum(m.exam_subject.pass_marks for m in marks)

    overall_percentage = round((float(total_obtained) / float(total_full) * 100), 2) if total_full > 0 else 0.00
    all_passed = all(m.is_passed for m in marks) if marks.exists() else False

    grade_points = [float(m.get_grade_point()) for m in marks if not m.is_absent]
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

        marks = StudentMark.objects.filter(
            exam_subject__in=exam_subjects,
            student__in=[e.student for e in enrollments]
        ).select_related('exam_subject', 'student')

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
            student_gps = []

            for es in exam_subjects:
                mark_obj = marks_map.get((student.id, es.id))
                if mark_obj:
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
                        student_gps.append(gp)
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

    marks = StudentMark.objects.filter(
        exam_subject__in=exam_subjects,
        student__in=[e.student for e in enrollments]
    )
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
        student_gps = []
        is_passed = True

        for es in exam_subjects:
            m = marks_map.get((st.id, es.id))
            if m:
                if m.is_absent:
                    row.append('Absent')
                    is_passed = False
                else:
                    student_total += float(m.marks_obtained)
                    row.append(f"{m.marks_obtained} ({m.get_grade()})")
                    student_gps.append(float(m.get_grade_point()))
                    if not m.is_passed:
                        is_passed = False
            else:
                row.append('-')
                is_passed = False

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


