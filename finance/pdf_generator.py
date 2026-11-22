import os
import io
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
