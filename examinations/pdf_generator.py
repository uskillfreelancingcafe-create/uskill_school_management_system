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
from core.storage import open_image_for_reportlab
from students.models import StudentEnrollment
from examinations.models import (
    StudentMark, GradeScale, link_combined_marks, prepare_marksheet_marks, get_curriculum_subject_grade_points,
    calculate_student_exam_result, resolve_overall_grade_and_remark, is_student_applicable_for_subject,
    ensure_exam_subjects_for_class, get_student_marksheet_marks, get_short_subject_name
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

    overall_percentage = round((float(total_obtained) / float(total_full) * 100), 2) if total_full > 0 else 0.00

    exam_res = calculate_student_exam_result(student, marks, cl)
    all_passed = exam_res['all_passed']
    is_incomplete = exam_res['is_incomplete']
    gpa = exam_res['gpa'] if exam_res['gpa'] is not None else 0.00
    overall_grade = exam_res['overall_grade']
    overall_remark = exam_res['overall_remark']

    # Calculate section rank
    section_rank = None
    if enrollment and cl:
        sec_enrollments = list(StudentEnrollment.objects.filter(
            session=exam.session,
            class_level=cl,
            section=enrollment.section
        ).select_related('student'))
        exam_subjects = ensure_exam_subjects_for_class(exam, cl)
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
            sm_raw = sec_marks_map.get(enr.student_id, [])
            app_es = [es for es in exam_subjects if is_student_applicable_for_subject(enr, es.subject, class_level=cl)]
            sm = [m for m in sm_raw if is_student_applicable_for_subject(enr, m.exam_subject.subject, class_level=cl)]
            s_res = calculate_student_exam_result(enr.student, sm, cl)
            is_inc = s_res['is_incomplete'] or (len(sm) < len(app_es))
            ranked.append({
                'student_id': enr.student_id,
                'tot': s_res['total_obtained'],
                'passed': s_res['all_passed'] and not is_inc,
                'incomplete': is_inc,
                'gpa': float(s_res['gpa']) if (s_res['gpa'] is not None and not is_inc) else 0.00,
                'roll': enr.roll_number,
            })
        passed_and_ranked = [r for r in ranked if r['passed'] and not r['incomplete']]
        passed_and_ranked.sort(key=lambda x: (-float(x['gpa']), -float(x['tot']), x['roll']))
        cur_pos = 1
        for r in passed_and_ranked:
            if r['student_id'] == student.id:
                section_rank = cur_pos
                break
            cur_pos += 1

    buffer = io.BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        rightMargin=27.6,
        leftMargin=27.6,
        topMargin=26,
        bottomMargin=26
    )

    styles = getSampleStyleSheet()

    # Dynamic scaling based on subject count to gracefully spread across A4 portrait page
    num_marks = len(marks)
    if num_marks <= 7:
        cell_font_size = 9.5
        cell_leading = 12.0
        pad_table = 7.5
        pad_meta = 5.0
        pad_summary = 5.5
        pad_legend = 3.8
        spacer_gap = 15
        sig_space = 45
    elif num_marks <= 10:
        cell_font_size = 9.0
        cell_leading = 11.5
        pad_table = 6.0
        pad_meta = 4.5
        pad_summary = 5.0
        pad_legend = 3.5
        spacer_gap = 13
        sig_space = 36
    elif num_marks <= 12:
        cell_font_size = 8.5
        cell_leading = 10.5
        pad_table = 4.8
        pad_meta = 3.8
        pad_summary = 4.2
        pad_legend = 2.8
        spacer_gap = 10
        sig_space = 28
    elif num_marks <= 14:
        cell_font_size = 8.0
        cell_leading = 9.6
        pad_table = 3.5
        pad_meta = 3.0
        pad_summary = 3.5
        pad_legend = 2.2
        spacer_gap = 8
        sig_space = 20
    else:
        cell_font_size = 7.2
        cell_leading = 8.5
        pad_table = 2.2
        pad_meta = 2.2
        pad_summary = 2.8
        pad_legend = 1.8
        spacer_gap = 6
        sig_space = 14

    # Custom typography styles
    style_school_name = ParagraphStyle(
        'SchoolName',
        parent=styles['Normal'],
        fontName='Helvetica-Bold',
        fontSize=16 if num_marks <= 10 else 14,
        leading=19 if num_marks <= 10 else 17,
        alignment=TA_CENTER,
        textColor=colors.HexColor('#0F172A')
    )
    style_school_motto = ParagraphStyle(
        'SchoolMotto',
        parent=styles['Normal'],
        fontName='Helvetica-Oblique',
        fontSize=8.5 if num_marks <= 10 else 7.5,
        leading=11 if num_marks <= 10 else 9.5,
        alignment=TA_CENTER,
        textColor=colors.HexColor('#475569')
    )
    style_school_contact = ParagraphStyle(
        'SchoolContact',
        parent=styles['Normal'],
        fontName='Helvetica',
        fontSize=8 if num_marks <= 10 else 7.5,
        leading=10 if num_marks <= 10 else 9.5,
        alignment=TA_CENTER,
        textColor=colors.HexColor('#64748B')
    )
    style_doc_title = ParagraphStyle(
        'DocTitle',
        parent=styles['Normal'],
        fontName='Helvetica-Bold',
        fontSize=12 if num_marks <= 10 else 10.5,
        leading=15 if num_marks <= 10 else 13,
        alignment=TA_CENTER,
        textColor=colors.HexColor('#1E40AF')
    )
    style_exam_subtitle = ParagraphStyle(
        'ExamSubtitle',
        parent=styles['Normal'],
        fontName='Helvetica-Bold',
        fontSize=9 if num_marks <= 10 else 8.5,
        leading=11.5 if num_marks <= 10 else 10.5,
        alignment=TA_CENTER,
        textColor=colors.HexColor('#334155')
    )

    style_cell_header = ParagraphStyle(
        'CellHeader',
        parent=styles['Normal'],
        fontName='Helvetica-Bold',
        fontSize=cell_font_size,
        leading=cell_leading,
        alignment=TA_CENTER,
        textColor=colors.white
    )
    style_cell_body = ParagraphStyle(
        'CellBody',
        parent=styles['Normal'],
        fontName='Helvetica',
        fontSize=cell_font_size,
        leading=cell_leading,
        alignment=TA_CENTER,
        textColor=colors.HexColor('#1E293B')
    )
    style_cell_left = ParagraphStyle(
        'CellBodyLeft',
        parent=styles['Normal'],
        fontName='Helvetica',
        fontSize=cell_font_size,
        leading=cell_leading,
        alignment=TA_LEFT,
        textColor=colors.HexColor('#1E293B')
    )
    style_meta_label = ParagraphStyle(
        'MetaLabel',
        parent=styles['Normal'],
        fontName='Helvetica-Bold',
        fontSize=8.5 if num_marks <= 10 else 8,
        leading=10.5 if num_marks <= 10 else 9.5,
        textColor=colors.HexColor('#475569')
    )
    style_meta_value = ParagraphStyle(
        'MetaVal',
        parent=styles['Normal'],
        fontName='Helvetica',
        fontSize=8.5 if num_marks <= 10 else 8,
        leading=10.5 if num_marks <= 10 else 9.5,
        textColor=colors.HexColor('#0F172A')
    )

    story = []

    # 1. School Logo & Header
    logo_flowable = None
    logo_buf = open_image_for_reportlab(getattr(school, 'logo', None))
    if logo_buf:
        try:
            logo_flowable = Image(logo_buf, width=0.85*inch, height=0.85*inch)
        except Exception:
            logo_flowable = None

    header_text_cells = [
        Paragraph(school.school_name, style_school_name),
        Spacer(1, 1),
        Paragraph(school.school_motto or "School Management System", style_school_motto),
        Spacer(1, 1),
        Paragraph(f"{school.address or ''} &bull; Tel: {school.phone or ''} &bull; Email: {school.email or ''}", style_school_contact),
    ]

    if logo_flowable:
        hdr_table = Table([[logo_flowable, header_text_cells]], colWidths=[1.0*inch, 6.5*inch])
        hdr_table.setStyle(TableStyle([
            ('VALIGN', (0,0), (-1,-1), 'MIDDLE'),
            ('ALIGN', (0,0), (0,0), 'CENTER'),
        ]))
        story.append(hdr_table)
    else:
        for p in header_text_cells:
            story.append(p)

    story.append(Spacer(1, spacer_gap))
    story.append(HRFlowable(width="100%", thickness=1, color=colors.HexColor('#2563EB'), spaceAfter=spacer_gap, spaceBefore=0))

    # 2. Document Title
    story.append(Paragraph("OFFICIAL STUDENT ACADEMIC MARKSHEET", style_doc_title))
    term_str = f" &bull; {exam.term.name}" if exam.term else ""
    story.append(Paragraph(f"{exam.name} &bull; Session: {exam.session.name}{term_str}", style_exam_subtitle))
    story.append(Spacer(1, spacer_gap))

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
            Paragraph(student.parent_name or "N/A", style_meta_value),
            Paragraph("Contact Phone:", style_meta_label),
            Paragraph(student.parent_phone or "N/A", style_meta_value),
        ],
    ]
    meta_table = Table(meta_table_data, colWidths=[1.35*inch, 2.40*inch, 1.35*inch, 2.40*inch])
    meta_table.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, -1), colors.HexColor('#F8FAFC')),
        ('BOX', (0, 0), (-1, -1), 0.75, colors.HexColor('#CBD5E1')),
        ('INNERGRID', (0, 0), (-1, -1), 0.5, colors.HexColor('#E2E8F0')),
        ('TOPPADDING', (0, 0), (-1, -1), pad_meta),
        ('BOTTOMPADDING', (0, 0), (-1, -1), pad_meta),
        ('LEFTPADDING', (0, 0), (-1, -1), 6),
        ('RIGHTPADDING', (0, 0), (-1, -1), 6),
    ]))
    story.append(meta_table)
    story.append(Spacer(1, spacer_gap))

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

    span_tuples = []
    for idx, m in enumerate(marks):
        comb = m.get_combined_context()
        short_name = getattr(m, 'short_name', None) or get_short_subject_name(m.exam_subject.subject)
        subj_display = short_name
        if comb and not comb.get('standalone_fallback'):
            if comb.get('is_incomplete'):
                subj_display = f"{short_name}<br/><font size='6' color='#4338CA'>Combined: -/{float(comb['combined_full']):g}</font>"
            else:
                if comb.get('has_cq') or comb.get('has_mcq'):
                    cq_tot = f"{float(comb.get('combined_cq', Decimal('0.00'))):g}"
                    mcq_tot = f"{float(comb.get('combined_mcq', Decimal('0.00'))):g}"
                    tot_halved = f"{float(comb.get('combined_total_halved', Decimal('0.00'))):g}"
                    subj_display = f"{short_name}<br/><font size='5.5' color='#4338CA'>Comb: CQ {cq_tot}+MCQ {mcq_tot}&rarr;Tot {tot_halved}</font>"
                else:
                    subj_display = f"{short_name}<br/><font size='6' color='#4338CA'>Combined: {float(comb['combined_score']):g}/{float(comb['combined_full']):g}</font>"

        is_unmk = getattr(m, 'is_unmarked', False)
        if is_unmk:
            cq_str = "-"
            mcq_str = "-"
            prac_str = "-"
            obt_str = "-"
            grade_str = "-"
            gp_str = "-"
            status_html = "<font color='#6B7280'><b>-</b></font>"
        elif m.is_absent:
            cq_str = "-"
            mcq_str = "-"
            prac_str = "-"
            obt_str = "Absent"
            grade_str = "Absent"
            gp_str = "0.00"
            status_html = "<font color='#DC2626'><b>ABSENT</b></font>"
        else:
            cq_str = f"{float(m.cq_marks):g}" if m.exam_subject.has_cq and m.cq_marks is not None else "-"
            mcq_str = f"{float(m.mcq_marks):g}" if m.exam_subject.has_mcq and m.mcq_marks is not None else "-"
            prac_str = f"{float(m.practical_marks):g}" if m.exam_subject.has_practical and m.practical_marks is not None else "-"
            obt_str = f"<b>{float(m.marks_obtained):g}</b>"
            grade_str = m.get_grade()
            gp_str = f"{float(m.get_grade_point()):.2f}"
            status_html = "<font color='#16A34A'><b>PASS</b></font>" if m.is_passed else "<font color='#DC2626'><b>FAIL</b></font>"

        if comb and not comb.get('standalone_fallback') and getattr(m, 'is_combined_head', False):
            if comb.get('is_incomplete'):
                grade_str = "-"
                gp_str = "-"
                status_html = "<font color='#D97706'><b>PENDING</b></font>"
            else:
                grade_str = comb['grade']
                gp_str = f"{float(comb['grade_point']):.2f}"
                status_html = "<font color='#16A34A'><b>PASS</b></font>" if comb['is_passed'] else "<font color='#DC2626'><b>FAIL</b></font>"

        r_curr = len(marks_table_data)

        if getattr(m, 'is_combined_head', False):
            # Paper 1: Render full row with combined grade, and record span to companion Paper 2
            marks_table_data.append([
                Paragraph(subj_display, style_cell_left),
                Paragraph(f"{float(m.exam_subject.full_marks):g}", style_cell_body),
                Paragraph(cq_str, style_cell_body),
                Paragraph(mcq_str, style_cell_body),
                Paragraph(prac_str, style_cell_body),
                Paragraph(obt_str, style_cell_body),
                Paragraph(f"<b>{grade_str}</b>", style_cell_body),
                Paragraph(gp_str, style_cell_body),
                Paragraph(status_html, style_cell_body),
            ])
            span_tuples.append((r_curr, r_curr + 1))
        elif getattr(m, 'is_combined_companion', False):
            # Paper 2: Empty placeholder cells for spanned Grade, GP, and Status columns
            marks_table_data.append([
                Paragraph(subj_display, style_cell_left),
                Paragraph(f"{float(m.exam_subject.full_marks):g}", style_cell_body),
                Paragraph(cq_str, style_cell_body),
                Paragraph(mcq_str, style_cell_body),
                Paragraph(prac_str, style_cell_body),
                Paragraph(obt_str, style_cell_body),
                "",
                "",
                "",
            ])
        else:
            marks_table_data.append([
                Paragraph(subj_display, style_cell_left),
                Paragraph(f"{float(m.exam_subject.full_marks):g}", style_cell_body),
                Paragraph(cq_str, style_cell_body),
                Paragraph(mcq_str, style_cell_body),
                Paragraph(prac_str, style_cell_body),
                Paragraph(obt_str, style_cell_body),
                Paragraph(f"<b>{grade_str}</b>", style_cell_body),
                Paragraph(gp_str, style_cell_body),
                Paragraph(status_html, style_cell_body),
            ])

    # Footer total row
    if is_incomplete:
        result_badge = "<font color='#D97706'><b>INCOMPLETE</b></font>"
        gpa_footer = "-"
    else:
        result_badge = "<font color='#16A34A'><b>PASSED</b></font>" if all_passed else "<font color='#DC2626'><b>FAILED</b></font>"
        gpa_footer = f"{gpa:.2f}"

    marks_table_data.append([
        Paragraph("<b>Grand Total</b>", style_cell_left),
        Paragraph(f"<b>{float(total_full):g}</b>", style_cell_body),
        Paragraph(f"<b>{float(total_cq_obtained):g}</b>", style_cell_body),
        Paragraph(f"<b>{float(total_mcq_obtained):g}</b>", style_cell_body),
        Paragraph(f"<b>{float(total_practical_obtained):g}</b>", style_cell_body),
        Paragraph(f"<b>{float(total_obtained):g}</b>", style_cell_body),
        Paragraph(f"<b>{overall_grade}</b>", style_cell_body),
        Paragraph(f"<b>{gpa_footer}</b>", style_cell_body),
        Paragraph(result_badge, style_cell_body),
    ])

    col_widths = [2.25*inch, 0.55*inch, 0.60*inch, 0.60*inch, 0.60*inch, 0.75*inch, 0.65*inch, 0.65*inch, 0.85*inch]
    marks_table = Table(marks_table_data, colWidths=col_widths, repeatRows=1)
    
    tstyle = [
        ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#1E3A8A')),
        ('TEXTCOLOR', (0, 0), (-1, 0), colors.white),
        ('ALIGN', (0, 0), (-1, -1), 'CENTER'),
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('TOPPADDING', (0, 0), (-1, -1), pad_table),
        ('BOTTOMPADDING', (0, 0), (-1, -1), pad_table),
        ('GRID', (0, 0), (-1, -1), 0.5, colors.HexColor('#CBD5E1')),
        ('BACKGROUND', (0, -1), (-1, -1), colors.HexColor('#E2E8F0')),
    ]
    # Alternating row colors
    for r_idx in range(1, len(marks_table_data) - 1):
        if r_idx % 2 == 0:
            tstyle.append(('BACKGROUND', (0, r_idx), (-1, r_idx), colors.HexColor('#F8FAFC')))

    # Apply vertical cell merges (SPAN) for combined Bangla & English grade rows
    for r1, r2 in span_tuples:
        tstyle.append(('SPAN', (6, r1), (6, r2)))
        tstyle.append(('SPAN', (7, r1), (7, r2)))
        tstyle.append(('SPAN', (8, r1), (8, r2)))
        tstyle.append(('VALIGN', (6, r1), (8, r2), 'MIDDLE'))
        tstyle.append(('ALIGN', (6, r1), (8, r2), 'CENTER'))
        tstyle.append(('BACKGROUND', (6, r1), (8, r2), colors.HexColor('#FFFFFF')))

    marks_table.setStyle(TableStyle(tstyle))
    story.append(marks_table)
    story.append(Spacer(1, spacer_gap))

    # 5. Performance Summary Card (Totals, Percentage, GPA, Total Grade, Result)
    if is_incomplete:
        result_text = "<font color='#D97706'><b>INCOMPLETE</b></font>"
        gpa_summary = "- / 5.00"
    else:
        result_text = "<font color='#16A34A'><b>PASSED</b></font>" if all_passed else "<font color='#DC2626'><b>FAILED</b></font>"
        gpa_summary = f"{gpa:.2f} / 5.00"
    rank_html = f"&bull; Rank: <b>#{section_rank}</b>" if section_rank else ""

    summary_data = [
        [
            Paragraph(f"<b>Total Score:</b> {float(total_obtained):g} / {float(total_full):g}", style_meta_value),
            Paragraph(f"<b>Percentage:</b> {overall_percentage:.2f}%", style_meta_value),
            Paragraph(f"<b>GPA:</b> {gpa_summary}", style_meta_value),
            Paragraph(f"<b>Total Grade:</b> <b>{overall_grade}</b> ({overall_remark})", style_meta_value),
            Paragraph(f"<b>Result:</b> {result_text} {rank_html}", style_meta_value),
        ]
    ]
    summary_table = Table(summary_data, colWidths=[1.70*inch, 1.25*inch, 1.25*inch, 1.75*inch, 1.55*inch])
    summary_table.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, -1), colors.HexColor('#EEF2FF')),
        ('BOX', (0, 0), (-1, -1), 0.75, colors.HexColor('#6366F1')),
        ('ALIGN', (0, 0), (-1, -1), 'CENTER'),
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('TOPPADDING', (0, 0), (-1, -1), pad_summary),
        ('BOTTOMPADDING', (0, 0), (-1, -1), pad_summary),
    ]))
    story.append(summary_table)
    story.append(Spacer(1, spacer_gap))

    # 6. Compact Grading Scale Legend
    grade_scales = GradeScale.objects.all().order_by('-min_score')
    if grade_scales.exists():
        legend_row = [Paragraph("<b>Grading Scale:</b>", style_cell_left)]
        for gs in grade_scales:
            legend_row.append(Paragraph(f"<b>{gs.grade_name}</b> ({int(gs.min_score)}-{int(gs.max_score)}% &bull; GPA {gs.grade_point})", style_cell_body))
        
        # Calculate dynamic column width
        num_scales = len(grade_scales)
        remaining_width = 6.4 * inch
        scale_col_width = remaining_width / max(num_scales, 1)
        scale_table = Table([legend_row], colWidths=[1.1*inch] + [scale_col_width]*num_scales)
        scale_table.setStyle(TableStyle([
            ('BACKGROUND', (0, 0), (-1, -1), colors.HexColor('#F1F5F9')),
            ('GRID', (0, 0), (-1, -1), 0.5, colors.HexColor('#E2E8F0')),
            ('TOPPADDING', (0, 0), (-1, -1), pad_legend),
            ('BOTTOMPADDING', (0, 0), (-1, -1), pad_legend),
            ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ]))
        story.append(scale_table)

    story.append(Spacer(1, sig_space))

    # 7. Signature Block (Teacher, Principal, Stamp)
    sig_data = [
        [
            Paragraph("____________________________<br/><b>Class Teacher's Signature</b>", style_cell_body),
            Paragraph("____________________________<br/><b>Headmaster / Principal</b>", style_cell_body),
            Paragraph("____________________________<br/><b>Date & Official Seal</b>", style_cell_body),
        ]
    ]
    sig_table = Table(sig_data, colWidths=[2.50*inch, 2.50*inch, 2.50*inch])
    sig_table.setStyle(TableStyle([
        ('ALIGN', (0, 0), (-1, -1), 'CENTER'),
        ('VALIGN', (0, 0), (-1, -1), 'BOTTOM'),
        ('TOPPADDING', (0, 0), (-1, -1), 3),
    ]))
    story.append(KeepTogether(sig_table))

    # Build the PDF
    doc.build(story)
    buffer.seek(0)
    return buffer.getvalue()
