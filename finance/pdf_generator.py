import os
import io
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib import colors
from reportlab.lib.units import inch
from reportlab.platypus import (
    SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, Image, KeepTogether, HRFlowable
)
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.enums import TA_CENTER, TA_LEFT, TA_RIGHT

from core.models import SchoolSetting
from students.models import StudentEnrollment
from .services import amount_to_taka_words

def generate_invoice_pdf(invoice, school=None):
    """
    Generates a professional, printable student fee invoice and payment receipt PDF
    for a given FeeInvoice instance using ReportLab.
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

    student = invoice.student
    enrollment = StudentEnrollment.objects.filter(
        student=student,
        session=invoice.session
    ).select_related('class_level', 'section').first()

    payments = invoice.payments.all().order_by('-payment_date')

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

    # Typography styles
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
        textColor=colors.HexColor('#059669')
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
        fontSize=8.5,
        leading=11,
        alignment=TA_CENTER,
        textColor=colors.HexColor('#1E293B')
    )
    style_cell_left = ParagraphStyle(
        'CellBodyLeft',
        parent=styles['Normal'],
        fontName='Helvetica',
        fontSize=8.5,
        leading=11,
        alignment=TA_LEFT,
        textColor=colors.HexColor('#1E293B')
    )
    style_cell_right = ParagraphStyle(
        'CellBodyRight',
        parent=styles['Normal'],
        fontName='Helvetica',
        fontSize=8.5,
        leading=11,
        alignment=TA_RIGHT,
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
    story.append(HRFlowable(width="100%", thickness=1.5, color=colors.HexColor('#059669'), spaceAfter=8, spaceBefore=0))

    # 2. Document Title & Invoice Meta Top Banner
    story.append(Paragraph("OFFICIAL STUDENT FEE INVOICE & PAYMENT RECEIPT", style_doc_title))
    story.append(Spacer(1, 8))

    status_color = '#16A34A' if invoice.status == 'PAID' else ('#D97706' if invoice.status == 'PARTIAL' else '#DC2626')
    status_badge_html = f"<font color='{status_color}'><b>{invoice.get_status_display().upper()}</b></font>"

    top_banner_data = [
        [
            Paragraph(f"<b>Invoice Number:</b> <font color='#1E40AF' size='+1'>{invoice.invoice_number}</font>", style_meta_value),
            Paragraph(f"<b>Issue Date:</b> {invoice.created_at.strftime('%b %d, %Y')}", style_meta_value),
            Paragraph(f"<b>Due Date:</b> {invoice.due_date.strftime('%b %d, %Y')}", style_meta_value),
            Paragraph(f"<b>Status:</b> {status_badge_html}", style_meta_value),
        ]
    ]
    top_table = Table(top_banner_data, colWidths=[2.2*inch, 1.7*inch, 1.7*inch, 1.7*inch])
    top_table.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, -1), colors.HexColor('#F1F5F9')),
        ('BOX', (0, 0), (-1, -1), 0.75, colors.HexColor('#CBD5E1')),
        ('ALIGN', (0, 0), (-1, -1), 'CENTER'),
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('TOPPADDING', (0, 0), (-1, -1), 6),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 6),
    ]))
    story.append(top_table)
    story.append(Spacer(1, 10))

    # 3. Student & Billed To Information Box
    class_str = enrollment.class_level.name if enrollment else "N/A"
    sec_str = enrollment.section.name if enrollment else "N/A"
    roll_str = str(enrollment.roll_number) if enrollment else "N/A"

    student_meta_data = [
        [
            Paragraph("Billed To Student:", style_meta_label),
            Paragraph(f"<b>{student.full_name}</b>", style_meta_value),
            Paragraph("Admission Number:", style_meta_label),
            Paragraph(student.admission_number, style_meta_value),
        ],
        [
            Paragraph("Class & Section:", style_meta_label),
            Paragraph(f"{class_str} - Section {sec_str} (Roll: {roll_str})", style_meta_value),
            Paragraph("Academic Session:", style_meta_label),
            Paragraph(invoice.session.name, style_meta_value),
        ],
        [
            Paragraph("Parent / Guardian:", style_meta_label),
            Paragraph(student.parent_name, style_meta_value),
            Paragraph("Parent Phone:", style_meta_label),
            Paragraph(student.parent_phone, style_meta_value),
        ],
        [
            Paragraph("Address:", style_meta_label),
            Paragraph(student.address or "N/A", style_meta_value),
            Paragraph("", style_meta_label),
            Paragraph("", style_meta_value),
        ],
    ]
    student_table = Table(student_meta_data, colWidths=[1.5*inch, 2.3*inch, 1.4*inch, 2.1*inch])
    student_table.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, -1), colors.HexColor('#F8FAFC')),
        ('BOX', (0, 0), (-1, -1), 0.75, colors.HexColor('#CBD5E1')),
        ('INNERGRID', (0, 0), (-1, -1), 0.5, colors.HexColor('#E2E8F0')),
        ('TOPPADDING', (0, 0), (-1, -1), 4),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 4),
        ('LEFTPADDING', (0, 0), (-1, -1), 6),
        ('RIGHTPADDING', (0, 0), (-1, -1), 6),
    ]))
    story.append(student_table)
    story.append(Spacer(1, 12))

    # 4. Invoiced Billing Details Table
    has_line_items = invoice.items.exists()

    if has_line_items:
        items_table_data = [
            [
                Paragraph("Fee Billing Item", style_cell_header),
                Paragraph("Unit Rate", style_cell_header),
                Paragraph("Qty / Period", style_cell_header),
                Paragraph("Concession", style_cell_header),
                Paragraph("Amount Billed", style_cell_header),
            ]
        ]
        for item in invoice.items.all():
            disc_str = f"-Tk. {item.discount_amount:,.2f}" if item.discount_amount > 0 else "-"
            qty_str = f"{item.quantity:.0f}" if item.quantity == int(item.quantity) else f"{item.quantity:.2f}"
            items_table_data.append([
                Paragraph(f"<b>{item.description}</b>", style_cell_left),
                Paragraph(f"Tk. {item.unit_price:,.2f}", style_cell_body),
                Paragraph(qty_str, style_cell_body),
                Paragraph(disc_str, style_cell_body),
                Paragraph(f"<b>Tk. {item.total_amount:,.2f}</b>", style_cell_right),
            ])

        # Footer rows
        footer_start_idx = len(items_table_data)
        items_table_data.extend([
            [
                Paragraph("<b>Total Amount Billed:</b>", style_cell_right),
                Paragraph("", style_cell_body),
                Paragraph("", style_cell_body),
                Paragraph("", style_cell_body),
                Paragraph(f"<b>Tk. {invoice.total_amount:,.2f}</b>", style_cell_right),
            ],
            [
                Paragraph("<b>Total Amount Paid:</b>", style_cell_right),
                Paragraph("", style_cell_body),
                Paragraph("", style_cell_body),
                Paragraph("", style_cell_body),
                Paragraph(f"<font color='#16A34A'><b>Tk. {invoice.total_paid:,.2f}</b></font>", style_cell_right),
            ],
            [
                Paragraph("<b>Balance Outstanding:</b>", style_cell_right),
                Paragraph("", style_cell_body),
                Paragraph("", style_cell_body),
                Paragraph("", style_cell_body),
                Paragraph(f"<font color='#DC2626'><b>Tk. {invoice.balance_due:,.2f}</b></font>", style_cell_right),
            ],
        ])

        items_table = Table(items_table_data, colWidths=[3.1*inch, 1.0*inch, 0.9*inch, 1.0*inch, 1.3*inch])
        table_styles = [
            ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#065F46')),
            ('TEXTCOLOR', (0, 0), (-1, 0), colors.white),
            ('GRID', (0, 0), (-1, footer_start_idx - 1), 0.5, colors.HexColor('#CBD5E1')),
            ('TOPPADDING', (0, 0), (-1, -1), 5),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 5),
            ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
            # Styling footer rows
            ('BACKGROUND', (0, footer_start_idx), (-1, -1), colors.HexColor('#F8FAFC')),
            ('SPAN', (0, footer_start_idx), (3, footer_start_idx)),
            ('SPAN', (0, footer_start_idx + 1), (3, footer_start_idx + 1)),
            ('SPAN', (0, footer_start_idx + 2), (3, footer_start_idx + 2)),
            ('LINEABOVE', (0, footer_start_idx), (-1, footer_start_idx), 1, colors.HexColor('#CBD5E1')),
            ('LINEBELOW', (0, footer_start_idx + 2), (-1, footer_start_idx + 2), 1.5, colors.HexColor('#CBD5E1')),
        ]
        items_table.setStyle(TableStyle(table_styles))
    else:
        items_table_data = [
            [
                Paragraph("Fee Billing Description", style_cell_header),
                Paragraph("Academic Session", style_cell_header),
                Paragraph("Due Date", style_cell_header),
                Paragraph("Amount Billed", style_cell_header),
            ],
            [
                Paragraph(f"<b>{invoice.title}</b><br/><font color='#64748B' size='-1'>Official institutional academic fee assessment</font>", style_cell_left),
                Paragraph(invoice.session.name, style_cell_body),
                Paragraph(invoice.due_date.strftime('%b %d, %Y'), style_cell_body),
                Paragraph(f"<b>Tk. {invoice.total_amount:,.2f}</b>", style_cell_right),
            ],
            [
                Paragraph("<b>Total Amount Billed:</b>", style_cell_right),
                Paragraph("", style_cell_body),
                Paragraph("", style_cell_body),
                Paragraph(f"<b>Tk. {invoice.total_amount:,.2f}</b>", style_cell_right),
            ],
            [
                Paragraph("<b>Total Amount Paid:</b>", style_cell_right),
                Paragraph("", style_cell_body),
                Paragraph("", style_cell_body),
                Paragraph(f"<font color='#16A34A'><b>Tk. {invoice.total_paid:,.2f}</b></font>", style_cell_right),
            ],
            [
                Paragraph("<b>Balance Outstanding:</b>", style_cell_right),
                Paragraph("", style_cell_body),
                Paragraph("", style_cell_body),
                Paragraph(f"<font color='#DC2626'><b>Tk. {invoice.balance_due:,.2f}</b></font>", style_cell_right),
            ],
        ]
        items_table = Table(items_table_data, colWidths=[3.7*inch, 1.2*inch, 1.1*inch, 1.3*inch])
        items_table.setStyle(TableStyle([
            ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#065F46')),
            ('TEXTCOLOR', (0, 0), (-1, 0), colors.white),
            ('GRID', (0, 0), (-1, 1), 0.5, colors.HexColor('#CBD5E1')),
            ('TOPPADDING', (0, 0), (-1, -1), 5),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 5),
            ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
            # Styling footer rows
            ('BACKGROUND', (0, 2), (-1, -1), colors.HexColor('#F8FAFC')),
            ('SPAN', (0, 2), (2, 2)),
            ('SPAN', (0, 3), (2, 3)),
            ('SPAN', (0, 4), (2, 4)),
            ('LINEABOVE', (0, 2), (-1, 2), 1, colors.HexColor('#CBD5E1')),
            ('LINEBELOW', (0, 4), (-1, 4), 1.5, colors.HexColor('#CBD5E1')),
        ]))

    story.append(items_table)
    story.append(Spacer(1, 14))

    # 5. Payment Transaction History
    story.append(Paragraph("<b>Recorded Payment Transactions & Receipts:</b>", style_meta_label))
    story.append(Spacer(1, 4))

    pay_table_data = [
        [
            Paragraph("Receipt No", style_cell_header),
            Paragraph("Payment Date", style_cell_header),
            Paragraph("Method", style_cell_header),
            Paragraph("Transaction Reference", style_cell_header),
            Paragraph("Received By", style_cell_header),
            Paragraph("Amount Paid", style_cell_header),
        ]
    ]

    if payments.exists():
        for p in payments:
            rec_user = p.received_by.get_full_name() or p.received_by.username if p.received_by else "System Cashier"
            pay_table_data.append([
                Paragraph(f"<b>{p.receipt_number}</b>", style_cell_body),
                Paragraph(p.payment_date.strftime('%b %d, %Y'), style_cell_body),
                Paragraph(p.get_payment_method_display(), style_cell_body),
                Paragraph(p.transaction_id or "-", style_cell_body),
                Paragraph(rec_user, style_cell_body),
                Paragraph(f"<font color='#16A34A'><b>Tk. {p.amount_paid:,.2f}</b></font>", style_cell_right),
            ])
    else:
        pay_table_data.append([
            Paragraph("<i>No payment transactions recorded yet.</i>", style_cell_body),
            Paragraph("", style_cell_body),
            Paragraph("", style_cell_body),
            Paragraph("", style_cell_body),
            Paragraph("", style_cell_body),
            Paragraph("Tk. 0.00", style_cell_right),
        ])

    pay_table = Table(pay_table_data, colWidths=[1.5*inch, 1.1*inch, 1.0*inch, 1.4*inch, 1.1*inch, 1.2*inch])
    pay_tstyle = [
        ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#334155')),
        ('TEXTCOLOR', (0, 0), (-1, 0), colors.white),
        ('GRID', (0, 0), (-1, -1), 0.5, colors.HexColor('#CBD5E1')),
        ('TOPPADDING', (0, 0), (-1, -1), 4),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 4),
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
    ]
    for r_idx in range(1, len(pay_table_data)):
        if r_idx % 2 == 0:
            pay_tstyle.append(('BACKGROUND', (0, r_idx), (-1, r_idx), colors.HexColor('#F8FAFC')))
    if not payments.exists():
        pay_tstyle.append(('SPAN', (0, 1), (4, 1)))

    pay_table.setStyle(TableStyle(pay_tstyle))
    story.append(pay_table)
    story.append(Spacer(1, 24))

    # 6. Official Signature & Stamp Block
    sig_data = [
        [
            Paragraph("____________________________<br/><b>Student / Guardian Signature</b>", style_cell_body),
            Paragraph("____________________________<br/><b>Accounts Officer / Cashier</b>", style_cell_body),
            Paragraph("____________________________<br/><b>Official School Seal & Date</b>", style_cell_body),
        ]
    ]
    sig_table = Table(sig_data, colWidths=[2.4*inch, 2.5*inch, 2.4*inch])
    sig_table.setStyle(TableStyle([
        ('ALIGN', (0, 0), (-1, -1), 'CENTER'),
        ('VALIGN', (0, 0), (-1, -1), 'BOTTOM'),
        ('TOPPADDING', (0, 0), (-1, -1), 8),
    ]))
    story.append(KeepTogether(sig_table))

    # Build PDF
    doc.build(story)
    buffer.seek(0)
    return buffer.getvalue()


def generate_3part_challan_pdf(invoice, school=None):
    """
    Generates an A4 Landscape, 3-column Fee Deposit Challan PDF:
      - Column 1: Bank Copy (To be retained by receiving bank)
      - Column 2: Student Copy (To be retained by student / guardian)
      - Column 3: School Copy (Return to school accounts to record payment)
    Separated by vertical cut lines.
    """
    if not school:
        school = SchoolSetting.objects.first()
        if not school:
            school = SchoolSetting(
                school_name="uSkill English Medium School",
                school_motto="Excellence in Education & Leadership",
                address="Education City",
                phone="+880 1700-000000",
                email="info@school.edu"
            )

    student = invoice.student
    enrollment = StudentEnrollment.objects.filter(
        student=student,
        session=invoice.session
    ).select_related('class_level', 'section').first()
    if not enrollment:
        enrollment = student.enrollments.select_related('class_level', 'section').order_by('-session__start_date').first()

    cls_name = enrollment.class_level.name if enrollment else "N/A"
    sec_name = enrollment.section.name if enrollment else "N/A"
    roll_no = str(enrollment.roll_number) if enrollment else "N/A"
    priv_name = student.get_privilege_display() if hasattr(student, 'get_privilege_display') else 'Regular'

    buffer = io.BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=landscape(A4),
        leftMargin=12,
        rightMargin=12,
        topMargin=12,
        bottomMargin=12
    )

    styles = getSampleStyleSheet()

    s_school = ParagraphStyle('ChallanSchool', fontName='Helvetica-Bold', fontSize=10, leading=12, alignment=TA_CENTER)
    s_sub = ParagraphStyle('ChallanSub', fontName='Helvetica', fontSize=6.5, leading=8.5, alignment=TA_CENTER, textColor=colors.HexColor('#475569'))
    s_badge = ParagraphStyle('ChallanBadge', fontName='Helvetica-Bold', fontSize=7.5, leading=9.5, alignment=TA_CENTER, textColor=colors.white)
    s_meta_l = ParagraphStyle('ChallanMetaL', fontName='Helvetica-Bold', fontSize=6.5, leading=8.5, textColor=colors.HexColor('#334155'))
    s_meta_v = ParagraphStyle('ChallanMetaV', fontName='Helvetica', fontSize=6.5, leading=8.5, textColor=colors.HexColor('#0F172A'))
    s_th = ParagraphStyle('ChallanTH', fontName='Helvetica-Bold', fontSize=6.5, leading=8.5, alignment=TA_CENTER, textColor=colors.white)
    s_td_l = ParagraphStyle('ChallanTDL', fontName='Helvetica', fontSize=6.5, leading=8.5, alignment=TA_LEFT)
    s_td_r = ParagraphStyle('ChallanTDR', fontName='Helvetica', fontSize=6.5, leading=8.5, alignment=TA_RIGHT)
    s_td_c = ParagraphStyle('ChallanTDC', fontName='Helvetica', fontSize=6.5, leading=8.5, alignment=TA_CENTER)
    s_note = ParagraphStyle('ChallanNote', fontName='Helvetica-Oblique', fontSize=5.5, leading=7, alignment=TA_CENTER, textColor=colors.HexColor('#64748B'))
    s_cut = ParagraphStyle('ChallanCut', fontName='Helvetica', fontSize=6.5, leading=8.5, alignment=TA_CENTER, textColor=colors.HexColor('#94A3B8'))

    due_amt = invoice.balance_due if invoice.balance_due > 0 else invoice.total_amount
    in_words = amount_to_taka_words(due_amt)

    def build_single_copy(copy_title, copy_sub, bg_color):
        elements = []
        # 1. School Header
        elements.append(Paragraph(f"<b>{school.school_name}</b>", s_school))
        elements.append(Paragraph(f"FEE DEPOSIT SLIP / BANK CHALLAN &bull; Session: {invoice.session.name}", s_sub))
        elements.append(Spacer(1, 2))

        # 2. Copy Label Badge
        badge_p = Paragraph(f"<b>{copy_title.upper()}</b> &bull; <font size='5.5'>{copy_sub}</font>", s_badge)
        b_table = Table([[badge_p]], colWidths=[250])
        b_table.setStyle(TableStyle([
            ('BACKGROUND', (0,0), (-1,-1), bg_color),
            ('ALIGN', (0,0), (-1,-1), 'CENTER'),
            ('VALIGN', (0,0), (-1,-1), 'MIDDLE'),
            ('TOPPADDING', (0,0), (-1,-1), 2),
            ('BOTTOMPADDING', (0,0), (-1,-1), 2),
        ]))
        elements.append(b_table)
        elements.append(Spacer(1, 3))

        # 3. Bank Info & Challan Meta
        status_txt = invoice.get_status_display().upper()
        bank_meta = [
            [Paragraph("<b>Bank:</b> Sonali Bank PLC", s_meta_l), Paragraph(f"<b>Challan:</b> {invoice.invoice_number}", s_meta_v)],
            [Paragraph("<b>A/C:</b> 01234567890 (Main Br)", s_meta_l), Paragraph(f"<b>Date:</b> {invoice.created_at.strftime('%d/%m/%Y')}", s_meta_v)],
            [Paragraph("<b>Due Date:</b> " + invoice.due_date.strftime('%d/%m/%Y'), s_meta_l), Paragraph(f"<b>Status:</b> {status_txt}", s_meta_v)],
        ]
        t_bank = Table(bank_meta, colWidths=[130, 120])
        t_bank.setStyle(TableStyle([
            ('TOPPADDING', (0,0), (-1,-1), 1),
            ('BOTTOMPADDING', (0,0), (-1,-1), 1),
            ('LEFTPADDING', (0,0), (-1,-1), 2),
            ('RIGHTPADDING', (0,0), (-1,-1), 2),
            ('LINEBELOW', (0,-1), (-1,-1), 0.5, colors.HexColor('#CBD5E1')),
        ]))
        elements.append(t_bank)
        elements.append(Spacer(1, 2))

        # 4. Student Metadata
        stu_meta = [
            [Paragraph(f"<b>Student:</b> {student.full_name[:24]}", s_meta_v), Paragraph(f"<b>ID:</b> {student.admission_number}", s_meta_v)],
            [Paragraph(f"<b>Class:</b> {cls_name} (Sec {sec_name}, Roll {roll_no})", s_meta_v), Paragraph(f"<b>Privilege:</b> {priv_name[:12]}", s_meta_v)],
        ]
        t_stu = Table(stu_meta, colWidths=[160, 90])
        t_stu.setStyle(TableStyle([
            ('TOPPADDING', (0,0), (-1,-1), 1),
            ('BOTTOMPADDING', (0,0), (-1,-1), 1),
            ('LEFTPADDING', (0,0), (-1,-1), 2),
            ('RIGHTPADDING', (0,0), (-1,-1), 2),
            ('LINEBELOW', (0,-1), (-1,-1), 0.5, colors.HexColor('#CBD5E1')),
        ]))
        elements.append(t_stu)
        elements.append(Spacer(1, 3))

        # 5. Fee Line Items Table
        it_rows = [[
            Paragraph("Particulars", s_th),
            Paragraph("Rate", s_th),
            Paragraph("Disc", s_th),
            Paragraph("Net (Tk.)", s_th),
        ]]

        if invoice.items.exists():
            for it in invoice.items.all():
                disc = f"-{it.discount_amount:g}" if it.discount_amount > 0 else "-"
                it_rows.append([
                    Paragraph(it.description[:22], s_td_l),
                    Paragraph(f"{it.unit_price:g}", s_td_c),
                    Paragraph(disc, s_td_c),
                    Paragraph(f"<b>{it.total_amount:g}</b>", s_td_r),
                ])
        else:
            it_rows.append([
                Paragraph(invoice.title[:22], s_td_l),
                Paragraph(f"{invoice.total_amount:g}", s_td_c),
                Paragraph("-", s_td_c),
                Paragraph(f"<b>{invoice.total_amount:g}</b>", s_td_r),
            ])

        # Totals
        it_rows.append([Paragraph("<b>Total Billed:</b>", s_td_r), "", "", Paragraph(f"<b>Tk. {invoice.total_amount:,.2f}</b>", s_td_r)])
        it_rows.append([Paragraph("<b>Amount Paid:</b>", s_td_r), "", "", Paragraph(f"Tk. {invoice.total_paid:,.2f}", s_td_r)])
        it_rows.append([Paragraph("<b>Net Payable Due:</b>", s_td_r), "", "", Paragraph(f"<font color='#B91C1C'><b>Tk. {invoice.balance_due:,.2f}</b></font>", s_td_r)])

        footer_idx = len(it_rows) - 3
        t_items = Table(it_rows, colWidths=[130, 38, 38, 44])
        t_items.setStyle(TableStyle([
            ('BACKGROUND', (0,0), (-1,0), colors.HexColor('#1E293B')),
            ('TOPPADDING', (0,0), (-1,-1), 1.5),
            ('BOTTOMPADDING', (0,0), (-1,-1), 1.5),
            ('LEFTPADDING', (0,0), (-1,-1), 2),
            ('RIGHTPADDING', (0,0), (-1,-1), 2),
            ('GRID', (0,0), (-1, footer_idx - 1), 0.5, colors.HexColor('#E2E8F0')),
            ('SPAN', (0, footer_idx), (2, footer_idx)),
            ('SPAN', (0, footer_idx+1), (2, footer_idx+1)),
            ('SPAN', (0, footer_idx+2), (2, footer_idx+2)),
            ('BACKGROUND', (0, footer_idx), (-1, -1), colors.HexColor('#F8FAFC')),
            ('LINEABOVE', (0, footer_idx), (-1, footer_idx), 0.75, colors.HexColor('#CBD5E1')),
            ('LINEBELOW', (0, -1), (-1, -1), 1, colors.HexColor('#CBD5E1')),
        ]))
        elements.append(t_items)
        elements.append(Spacer(1, 2))

        # 6. In Words
        elements.append(Paragraph(f"<b>In Words:</b> {in_words}", ParagraphStyle('ChallanWrd', fontName='Helvetica', fontSize=5.8, leading=7.5)))
        elements.append(Spacer(1, 6))

        # 7. Signatures
        sig_data = [
            ['_________________', '_________________', '_________________'],
            ['Depositor / Student', 'Bank Cashier / Seal', 'School Accounts']
        ]
        t_sig = Table(sig_data, colWidths=[83, 84, 83])
        t_sig.setStyle(TableStyle([
            ('ALIGN', (0,0), (-1,-1), 'CENTER'),
            ('FONTNAME', (0,0), (-1,-1), 'Helvetica'),
            ('FONTSIZE', (0,0), (-1,-1), 5.5),
            ('LEADING', (0,0), (-1,-1), 7),
            ('TOPPADDING', (0,0), (-1,-1), 1),
            ('BOTTOMPADDING', (0,0), (-1,-1), 1),
            ('TEXTCOLOR', (0,0), (-1,-1), colors.HexColor('#475569')),
        ]))
        elements.append(t_sig)
        elements.append(Spacer(1, 2))
        elements.append(Paragraph(f"&bull; <i>{copy_title}: {copy_sub}</i>", s_note))
        return elements

    c_bank = build_single_copy("1. Bank Copy", "To be kept in bank upon deposit", colors.HexColor('#475569'))
    c_stu = build_single_copy("2. Student Copy", "To be kept by student / guardian", colors.HexColor('#1E40AF'))
    c_sch = build_single_copy("3. School Copy", "Return to school to record payment", colors.HexColor('#0F172A'))

    main_table = Table([[c_bank, c_stu, c_sch]], colWidths=[264, 264, 264])
    main_table.setStyle(TableStyle([
        ('VALIGN', (0,0), (-1,-1), 'TOP'),
        ('TOPPADDING', (0,0), (-1,-1), 0),
        ('BOTTOMPADDING', (0,0), (-1,-1), 0),
        ('LEFTPADDING', (0,0), (-1,-1), 6),
        ('RIGHTPADDING', (0,0), (-1,-1), 6),
        ('LINEBEFORE', (1,0), (1,-1), 1, colors.HexColor('#94A3B8')),
        ('LINEBEFORE', (2,0), (2,-1), 1, colors.HexColor('#94A3B8')),
    ]))

    doc.build([main_table])
    buffer.seek(0)
    return buffer.getvalue()
