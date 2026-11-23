import os
import io
from decimal import Decimal
from reportlab.lib.pagesizes import A4
from reportlab.lib import colors
from reportlab.lib.units import inch
from reportlab.platypus import (
    SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, Image, KeepTogether, HRFlowable
)
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.enums import TA_CENTER, TA_LEFT, TA_RIGHT

from core.models import SchoolSetting
from students.models import StudentEnrollment
from examinations.models import (
    StudentMark, GradeScale, link_combined_marks, get_curriculum_subject_grade_points,
    resolve_overall_grade_and_remark
)

def generate_report_card_pdf(student, exam, school=None):
    """
    Generates a high-quality, printable official academic marksheet PDF
    for a given student and examination using ReportLab.
    """
    if not school:
        school = SchoolSetting.objects.first()
        if not school:
            school = SchoolSetting(
                school_name="EduManage International School",
                school_motto="Excellence in Education & Leadership",
                address="100 Academic Way, Education City",
                phone="+1 (555) 019-2834",
                email="info@edumanage.edu"
            )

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

    # Component totals
    total_cq_obtained = sum(m.cq_marks or Decimal('0.00') for m in marks if not m.is_absent and m.exam_subject.has_cq)
    total_mcq_obtained = sum(m.mcq_marks or Decimal('0.00') for m in marks if not m.is_absent and m.exam_subject.has_mcq)
    total_practical_obtained = sum(m.practical_marks or Decimal('0.00') for m in marks if not m.is_absent and m.exam_subject.has_practical)

    total_cq_full = sum(m.exam_subject.cq_full_marks for m in marks if m.exam_subject.has_cq)
    total_mcq_full = sum(m.exam_subject.mcq_full_marks for m in marks if m.exam_subject.has_mcq)
    total_practical_full = sum(m.exam_subject.practical_full_marks for m in marks if m.exam_subject.has_practical)

    overall_percentage = round((float(total_obtained) / float(total_full) * 100), 2) if total_full > 0 else 0.00
    all_passed = all(m.is_passed for m in marks) if marks else False

    grade_points = get_curriculum_subject_grade_points(marks, cl)
    gpa = round(sum(grade_points) / len(grade_points), 2) if grade_points else 0.00

    overall_grade, overall_remark = resolve_overall_grade_and_remark(gpa, is_passed=all_passed)

    # Calculate section rank
    section_rank = None
    if enrollment and cl:
        sec_enrollments = list(StudentEnrollment.objects.filter(
            session=exam.session,
            class_level=cl,
            section=enrollment.section
        ).select_related('student'))
        sec_marks = list(StudentMark.objects.filter(
            exam_subject__exam=exam,
            exam_subject__class_level=cl,
            student__in=[e.student for e in sec_enrollments]
        ).select_related('exam_subject__subject', 'exam_subject__class_level'))
        link_combined_marks(sec_marks, cl)

        sec_marks_map = {}
        for smk in sec_marks:
            sec_marks_map.setdefault(smk.student_id, []).append(smk)

        ranked = []
        for enr in sec_enrollments:
            sm = sec_marks_map.get(enr.student_id, [])
            stot = sum(m.marks_obtained for m in sm if not m.is_absent)
            spassed = all(m.is_passed for m in sm) if sm else False
            sgps = get_curriculum_subject_grade_points(sm, cl)
            sgpa = round(sum(sgps) / len(sgps), 2) if sgps else Decimal('0.00')
            ranked.append({
                'student_id': enr.student_id,
                'tot': stot,
                'passed': spassed,
                'gpa': sgpa,
                'roll': enr.roll_number,
            })
        ranked.sort(key=lambda x: (not x['passed'], -float(x['gpa']), -float(x['tot']), x['roll']))
        cur_pos = 1
        for r in ranked:
            if r['passed']:
                if r['student_id'] == student.id:
                    section_rank = cur_pos
                    break
                cur_pos += 1

    buffer = io.BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        rightMargin=36,
        leftMargin=36,
        topMargin=36,
        bottomMargin=36
    )

    styles = getSampleStyleSheet()

    # Custom typography styles
    style_school_name = ParagraphStyle(
        'SchoolName',
        parent=styles['Normal'],
        fontName='Helvetica-Bold',
        fontSize=18,
        leading=22,
        alignment=TA_CENTER,
        textColor=colors.HexColor('#0F172A')
    )
    style_school_motto = ParagraphStyle(
        'SchoolMotto',
        parent=styles['Normal'],
        fontName='Helvetica-Oblique',
        fontSize=9,
        leading=12,
        alignment=TA_CENTER,
        textColor=colors.HexColor('#475569')
    )
    style_school_contact = ParagraphStyle(
        'SchoolContact',
        parent=styles['Normal'],
        fontName='Helvetica',
        fontSize=8,
        leading=11,
        alignment=TA_CENTER,
        textColor=colors.HexColor('#64748B')
    )
    style_doc_title = ParagraphStyle(
        'DocTitle',
        parent=styles['Normal'],
        fontName='Helvetica-Bold',
        fontSize=13,
        leading=16,
        alignment=TA_CENTER,
        textColor=colors.HexColor('#1E40AF')
    )
    style_exam_subtitle = ParagraphStyle(
        'ExamSubtitle',
        parent=styles['Normal'],
        fontName='Helvetica-Bold',
        fontSize=10,
        leading=13,
        alignment=TA_CENTER,
        textColor=colors.HexColor('#334155')
    )

    style_cell_header = ParagraphStyle(
        'CellHeader',
        parent=styles['Normal'],
        fontName='Helvetica-Bold',
        fontSize=8.5,
        leading=11,
        alignment=TA_CENTER,
        textColor=colors.white
    )
    style_cell_body = ParagraphStyle(
        'CellBody',
        parent=styles['Normal'],
        fontName='Helvetica',
        fontSize=8,
        leading=10,
        alignment=TA_CENTER,
        textColor=colors.HexColor('#1E293B')
    )
    style_cell_left = ParagraphStyle(
        'CellBodyLeft',
        parent=styles['Normal'],
        fontName='Helvetica',
        fontSize=8,
        leading=10,
        alignment=TA_LEFT,
        textColor=colors.HexColor('#1E293B')
    )
    style_meta_label = ParagraphStyle(
        'MetaLabel',
        parent=styles['Normal'],
        fontName='Helvetica-Bold',
        fontSize=8.5,
        leading=11,
        textColor=colors.HexColor('#475569')
    )
    style_meta_value = ParagraphStyle(
        'MetaVal',
        parent=styles['Normal'],
        fontName='Helvetica',
        fontSize=8.5,
        leading=11,
        textColor=colors.HexColor('#0F172A')
    )

    story = []

    # 1. School Logo & Header
    header_data = []
    logo_flowable = None
    if school.logo and hasattr(school.logo, 'path') and os.path.exists(school.logo.path):
        try:
            logo_flowable = Image(school.logo.path, width=1.1*inch, height=1.1*inch)
        except Exception:
            logo_flowable = None

    header_text_cells = [
        Paragraph(school.school_name, style_school_name),
        Spacer(1, 2),
        Paragraph(school.school_motto or "School Management System", style_school_motto),
        Spacer(1, 2),
        Paragraph(f"{school.address or ''} &bull; Tel: {school.phone or ''} &bull; Email: {school.email or ''}", style_school_contact),
    ]

    if logo_flowable:
        hdr_table = Table([[logo_flowable, header_text_cells]], colWidths=[1.3*inch, 6.0*inch])
        hdr_table.setStyle(TableStyle([
            ('VALIGN', (0,0), (-1,-1), 'MIDDLE'),
            ('ALIGN', (0,0), (0,0), 'CENTER'),
        ]))
        story.append(hdr_table)
    else:
        for p in header_text_cells:
            story.append(p)

    story.append(Spacer(1, 8))
    story.append(HRFlowable(width="100%", thickness=1.5, color=colors.HexColor('#2563EB'), spaceAfter=8, spaceBefore=0))

    # 2. Document Title
    story.append(Paragraph("OFFICIAL STUDENT ACADEMIC MARKSHEET", style_doc_title))
    term_str = f" &bull; {exam.term.name}" if exam.term else ""
    story.append(Paragraph(f"{exam.name} &bull; Session: {exam.session.name}{term_str}", style_exam_subtitle))
    story.append(Spacer(1, 10))

    # 3. Student Information Box (2-column table with background)
    class_str = enrollment.class_level.name if enrollment else "N/A"
    sec_str = enrollment.section.name if enrollment else "N/A"
    roll_str = str(enrollment.roll_number) if enrollment else "N/A"
    group_str = f" ({enrollment.group})" if (enrollment and enrollment.group) else ""

    meta_table_data = [
        [
            Paragraph("Student Name:", style_meta_label),
            Paragraph(f"<b>{student.full_name}</b>", style_meta_value),
            Paragraph("Admission No:", style_meta_label),
            Paragraph(student.admission_number, style_meta_value),
        ],
        [
            Paragraph("Class & Group:", style_meta_label),
            Paragraph(f"{class_str}{group_str}", style_meta_value),
            Paragraph("Section & Roll:", style_meta_label),
            Paragraph(f"Sec {sec_str} &bull; Roll: {roll_str}", style_meta_value),
        ],
        [
            Paragraph("Parent / Guardian:", style_meta_label),
            Paragraph(student.parent_name, style_meta_value),
            Paragraph("Contact Phone:", style_meta_label),
            Paragraph(student.parent_phone, style_meta_value),
        ],
    ]
    meta_table = Table(meta_table_data, colWidths=[1.5*inch, 2.3*inch, 1.4*inch, 2.1*inch])
    meta_table.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, -1), colors.HexColor('#F8FAFC')),
        ('BOX', (0, 0), (-1, -1), 0.75, colors.HexColor('#CBD5E1')),
        ('INNERGRID', (0, 0), (-1, -1), 0.5, colors.HexColor('#E2E8F0')),
        ('TOPPADDING', (0, 0), (-1, -1), 4),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 4),
        ('LEFTPADDING', (0, 0), (-1, -1), 6),
        ('RIGHTPADDING', (0, 0), (-1, -1), 6),
    ]))
    story.append(meta_table)
    story.append(Spacer(1, 12))

    # 4. Subject Marks Table with CQ, MCQ, Practical, Total, Grading & Total Grade
    marks_table_data = [
        [
            Paragraph("Subject", style_cell_header),
            Paragraph("Full", style_cell_header),
            Paragraph("CQ", style_cell_header),
            Paragraph("MCQ", style_cell_header),
            Paragraph("Practical", style_cell_header),
            Paragraph("Total", style_cell_header),
            Paragraph("Grade", style_cell_header),
            Paragraph("GP", style_cell_header),
            Paragraph("Status", style_cell_header),
        ]
    ]

    for m in marks:
        comb = m.get_combined_context()
        subj_display = m.exam_subject.subject.name
        if comb and not comb.get('standalone_fallback'):
            subj_display = f"{m.exam_subject.subject.name}<br/><font size='6.5' color='#4338CA'>Combined: {comb['combined_score']:g}/150 (Pass &ge; 49.5)</font>"

        if m.is_absent:
            cq_str = "-"
            mcq_str = "-"
            prac_str = "-"
            obt_str = "Absent"
            status_html = "<font color='#DC2626'><b>ABSENT</b></font>"
        else:
            cq_str = f"{m.cq_marks:g}" if m.exam_subject.has_cq and m.cq_marks is not None else "-"
            mcq_str = f"{m.mcq_marks:g}" if m.exam_subject.has_mcq and m.mcq_marks is not None else "-"
            prac_str = f"{m.practical_marks:g}" if m.exam_subject.has_practical and m.practical_marks is not None else "-"
            obt_str = f"<b>{m.marks_obtained:g}</b>"
            status_html = "<font color='#16A34A'><b>PASS</b></font>" if m.is_passed else "<font color='#DC2626'><b>FAIL</b></font>"

        grade_str = m.get_grade()
        gp_str = f"{float(m.get_grade_point()):.2f}"

        marks_table_data.append([
            Paragraph(subj_display, style_cell_left),
            Paragraph(f"{m.exam_subject.full_marks:g}", style_cell_body),
            Paragraph(cq_str, style_cell_body),
            Paragraph(mcq_str, style_cell_body),
            Paragraph(prac_str, style_cell_body),
            Paragraph(obt_str, style_cell_body),
            Paragraph(f"<b>{grade_str}</b>", style_cell_body),
            Paragraph(gp_str, style_cell_body),
            Paragraph(status_html, style_cell_body),
        ])

    # Footer total row
    result_badge = "<font color='#16A34A'><b>PASSED</b></font>" if all_passed else "<font color='#DC2626'><b>FAILED</b></font>"
    marks_table_data.append([
        Paragraph("<b>Grand Total</b>", style_cell_left),
        Paragraph(f"<b>{total_full:g}</b>", style_cell_body),
        Paragraph(f"<b>{total_cq_obtained:g}</b>", style_cell_body),
        Paragraph(f"<b>{total_mcq_obtained:g}</b>", style_cell_body),
        Paragraph(f"<b>{total_practical_obtained:g}</b>", style_cell_body),
        Paragraph(f"<b>{total_obtained:g}</b>", style_cell_body),
        Paragraph(f"<b>{overall_grade}</b>", style_cell_body),
        Paragraph(f"<b>{gpa:.2f}</b>", style_cell_body),
        Paragraph(result_badge, style_cell_body),
    ])

    col_widths = [2.2*inch, 0.60*inch, 0.60*inch, 0.60*inch, 0.60*inch, 0.70*inch, 0.60*inch, 0.60*inch, 0.70*inch]
    marks_table = Table(marks_table_data, colWidths=col_widths, repeatRows=1)
    
    tstyle = [
        ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#1E3A8A')),
        ('TEXTCOLOR', (0, 0), (-1, 0), colors.white),
        ('ALIGN', (0, 0), (-1, -1), 'CENTER'),
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('TOPPADDING', (0, 0), (-1, -1), 4),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 4),
        ('GRID', (0, 0), (-1, -1), 0.5, colors.HexColor('#CBD5E1')),
        ('BACKGROUND', (0, -1), (-1, -1), colors.HexColor('#E2E8F0')),
    ]
    # Alternating row colors
    for r_idx in range(1, len(marks_table_data) - 1):
        if r_idx % 2 == 0:
            tstyle.append(('BACKGROUND', (0, r_idx), (-1, r_idx), colors.HexColor('#F8FAFC')))
    marks_table.setStyle(TableStyle(tstyle))
    story.append(marks_table)
    story.append(Spacer(1, 10))

    # 5. Performance Summary Card (Totals, Percentage, GPA, Total Grade, Result)
    result_text = "<font color='#16A34A'><b>PASSED</b></font>" if all_passed else "<font color='#DC2626'><b>FAILED</b></font>"
    rank_html = f"&bull; Rank: <b>#{section_rank}</b>" if section_rank else ""

    summary_data = [
        [
            Paragraph(f"<b>Total Score:</b> {total_obtained:g} / {total_full:g}", style_meta_value),
            Paragraph(f"<b>Percentage:</b> {overall_percentage:.2f}%", style_meta_value),
            Paragraph(f"<b>GPA:</b> {gpa:.2f} / 5.00", style_meta_value),
            Paragraph(f"<b>Total Grade:</b> <b>{overall_grade}</b> ({overall_remark})", style_meta_value),
            Paragraph(f"<b>Result:</b> {result_text} {rank_html}", style_meta_value),
        ]
    ]
    summary_table = Table(summary_data, colWidths=[1.6*inch, 1.3*inch, 1.3*inch, 1.7*inch, 1.3*inch])
    summary_table.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, -1), colors.HexColor('#EEF2FF')),
        ('BOX', (0, 0), (-1, -1), 1, colors.HexColor('#6366F1')),
        ('ALIGN', (0, 0), (-1, -1), 'CENTER'),
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('TOPPADDING', (0, 0), (-1, -1), 6),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 6),
    ]))
    story.append(summary_table)
    story.append(Spacer(1, 12))

    # 6. Compact Grading Scale Legend
    grade_scales = GradeScale.objects.all().order_by('-min_score')
    if grade_scales.exists():
        legend_row = [Paragraph("<b>Grading Scale:</b>", style_cell_left)]
        for gs in grade_scales:
            legend_row.append(Paragraph(f"<b>{gs.grade_name}</b> ({int(gs.min_score)}-{int(gs.max_score)}% &bull; GPA {gs.grade_point})", style_cell_body))
        
        # Calculate dynamic column width
        num_scales = len(grade_scales)
        remaining_width = 6.2 * inch
        scale_col_width = remaining_width / max(num_scales, 1)
        scale_table = Table([legend_row], colWidths=[1.1*inch] + [scale_col_width]*num_scales)
        scale_table.setStyle(TableStyle([
            ('BACKGROUND', (0, 0), (-1, -1), colors.HexColor('#F1F5F9')),
            ('GRID', (0, 0), (-1, -1), 0.5, colors.HexColor('#E2E8F0')),
            ('TOPPADDING', (0, 0), (-1, -1), 3),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 3),
            ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ]))
        story.append(scale_table)

    story.append(Spacer(1, 24))

    # 7. Signature Block (Teacher, Principal, Stamp)
    sig_data = [
        [
            Paragraph("____________________________<br/><b>Class Teacher's Signature</b>", style_cell_body),
            Paragraph("____________________________<br/><b>Headmaster / Principal</b>", style_cell_body),
            Paragraph("____________________________<br/><b>Date & Official Seal</b>", style_cell_body),
        ]
    ]
    sig_table = Table(sig_data, colWidths=[2.4*inch, 2.5*inch, 2.4*inch])
    sig_table.setStyle(TableStyle([
        ('ALIGN', (0, 0), (-1, -1), 'CENTER'),
        ('VALIGN', (0, 0), (-1, -1), 'BOTTOM'),
        ('TOPPADDING', (0, 0), (-1, -1), 8),
    ]))
    story.append(KeepTogether(sig_table))

    # Build the PDF
    doc.build(story)
    buffer.seek(0)
    return buffer.getvalue()
