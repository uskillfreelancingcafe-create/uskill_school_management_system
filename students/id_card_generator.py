import os
import io
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import inch
from reportlab.lib import colors
from reportlab.pdfgen import canvas
from reportlab.graphics.shapes import Drawing
from reportlab.graphics.barcode import code128
from reportlab.graphics.barcode.qr import QrCodeWidget
from reportlab.graphics import renderPDF, renderSVG
from reportlab.lib.utils import ImageReader

from core.models import SchoolSetting, AcademicSession
from core.storage import open_image_for_reportlab
from students.models import StudentEnrollment

CARD_WIDTH = 3.375 * inch
CARD_HEIGHT = 2.125 * inch

def get_student_qr_svg(admission_number, size=64):
    """
    Generates a clean inline SVG string representing the student's Attendance QR Code.
    Can be rendered safely inside HTML templates with `|safe`.
    """
    qr = QrCodeWidget(str(admission_number))
    bounds = qr.getBounds()
    qw = bounds[2] - bounds[0]
    qh = bounds[3] - bounds[1]
    d = Drawing(size, size, transform=[size / qw, 0, 0, size / qh, 0, 0])
    d.add(qr)
    svg = renderSVG.drawToString(d)
    svg_idx = svg.find('<svg')
    if svg_idx != -1:
        svg = svg[svg_idx:]
    return svg

def draw_id_card(c, x, y, student, enrollment=None, school=None):
    """
    Renders a single standard CR80 Student ID Card onto the canvas
    at origin coordinate (x, y).
    """
    if not school:
        school = SchoolSetting.objects.first()
        if not school:
            school = SchoolSetting(
                school_name="EduManage International School",
                school_motto="Excellence in Education",
                phone="+1 (555) 019-2834"
            )

    w = CARD_WIDTH
    h = CARD_HEIGHT

    c.saveState()

    # 1. Card Outer Boundary & Clipping
    # Background
    c.setFillColor(colors.white)
    c.setStrokeColor(colors.HexColor('#CBD5E1'))
    c.setLineWidth(0.75)
    c.roundRect(x, y, w, h, 6, fill=1, stroke=1)

    # 2. Top Header Banner
    banner_height = 0.44 * inch
    c.setFillColor(colors.HexColor('#1E3A8A')) # Deep Navy
    # Header rectangle with top rounded corners
    c.rect(x, y + h - banner_height, w, banner_height, fill=1, stroke=0)

    # School Logo or Crest on Header
    logo_drawn = False
    logo_buf = open_image_for_reportlab(getattr(school, 'logo', None))
    if logo_buf:
        try:
            c.drawImage(
                ImageReader(logo_buf),
                x + 0.08 * inch,
                y + h - banner_height + 0.05 * inch,
                width=0.34 * inch,
                height=0.34 * inch,
                preserveAspectRatio=True,
                mask='auto'
            )
            logo_drawn = True
        except Exception:
            logo_drawn = False

    # School Name Text
    text_x = (x + 0.48 * inch) if logo_drawn else (x + w / 2.0)
    text_align = 'left' if logo_drawn else 'center'

    c.setFillColor(colors.white)
    c.setFont('Helvetica-Bold', 8)
    if text_align == 'center':
        c.drawCentredString(text_x, y + h - 0.18 * inch, school.school_name[:36])
        c.setFont('Helvetica-Bold', 5.5)
        c.setFillColor(colors.HexColor('#93C5FD')) # Light blue accent
        c.drawCentredString(text_x, y + h - 0.32 * inch, "STUDENT IDENTITY CARD")
    else:
        c.drawString(text_x, y + h - 0.18 * inch, school.school_name[:30])
        c.setFont('Helvetica-Bold', 5.5)
        c.setFillColor(colors.HexColor('#93C5FD'))
        c.drawString(text_x, y + h - 0.32 * inch, "STUDENT IDENTITY CARD")

    # Accent divider under header
    c.setFillColor(colors.HexColor('#F59E0B')) # Amber gold stripe
    c.rect(x, y + h - banner_height - 1.5, w, 1.5, fill=1, stroke=0)

    # 3. Student Photo Box (Left)
    photo_x = x + 0.12 * inch
    photo_y = y + 0.46 * inch
    photo_w = 0.80 * inch
    photo_h = 1.05 * inch

    c.setFillColor(colors.HexColor('#F1F5F9'))
    c.setStrokeColor(colors.HexColor('#94A3B8'))
    c.setLineWidth(0.5)
    c.roundRect(photo_x, photo_y, photo_w, photo_h, 3, fill=1, stroke=1)

    photo_drawn = False
    photo_buf = open_image_for_reportlab(getattr(student, 'photo', None))
    if photo_buf:
        try:
            c.drawImage(
                ImageReader(photo_buf),
                photo_x + 1,
                photo_y + 1,
                width=photo_w - 2,
                height=photo_h - 2,
                preserveAspectRatio=True,
                mask='auto'
            )
            photo_drawn = True
        except Exception:
            photo_drawn = False

    if not photo_drawn:
        # Draw placeholder avatar
        c.setFillColor(colors.HexColor('#64748B'))
        c.setFont('Helvetica-Bold', 14)
        c.drawCentredString(photo_x + photo_w / 2.0, photo_y + photo_h / 2.0 - 5, student.first_name[:1].upper())
        c.setFont('Helvetica', 5)
        c.drawCentredString(photo_x + photo_w / 2.0, photo_y + 0.1 * inch, "PHOTO")

    # 4. Student Information Fields (Center)
    info_x = x + 0.98 * inch
    start_y = y + h - banner_height - 0.18 * inch

    # Student Full Name
    c.setFillColor(colors.HexColor('#0F172A'))
    c.setFont('Helvetica-Bold', 8)
    full_name = student.full_name[:20]
    c.drawString(info_x, start_y, full_name)

    # Details rows
    c.setFont('Helvetica-Bold', 5.5)
    c.setFillColor(colors.HexColor('#475569'))
    val_x = info_x + 0.58 * inch

    c.drawString(info_x, start_y - 0.14 * inch, "Adm No:")
    c.drawString(info_x, start_y - 0.28 * inch, "Class & Sec:")
    c.drawString(info_x, start_y - 0.42 * inch, "Roll No:")
    c.drawString(info_x, start_y - 0.56 * inch, "Blood Grp:")
    c.drawString(info_x, start_y - 0.70 * inch, "Emergency:")

    # Values
    c.setFont('Helvetica', 5.5)
    c.setFillColor(colors.HexColor('#0F172A'))
    c.drawString(val_x, start_y - 0.14 * inch, student.admission_number)

    class_str = f"{enrollment.class_level.name} - {enrollment.section.name}" if enrollment else "N/A"
    c.drawString(val_x, start_y - 0.28 * inch, class_str[:15])

    roll_str = f"#{enrollment.roll_number}" if enrollment else "N/A"
    c.drawString(val_x, start_y - 0.42 * inch, roll_str)

    blood_str = student.blood_group or "N/A"
    c.setFillColor(colors.HexColor('#DC2626') if student.blood_group else colors.HexColor('#0F172A'))
    c.drawString(val_x, start_y - 0.56 * inch, blood_str)

    c.setFillColor(colors.HexColor('#0F172A'))
    phone_str = student.parent_phone or school.phone or "N/A"
    c.drawString(val_x, start_y - 0.70 * inch, phone_str[:15])

    # 5. Dedicated Attendance QR Code (Right)
    qr_size = 0.72 * inch
    qr_x = x + w - 0.84 * inch
    qr_y = y + 0.58 * inch

    # Background card for QR
    c.setFillColor(colors.white)
    c.setStrokeColor(colors.HexColor('#E2E8F0'))
    c.setLineWidth(0.5)
    c.roundRect(qr_x - 3, qr_y - 3, qr_size + 6, qr_size + 6, 4, fill=1, stroke=1)

    try:
        qr = QrCodeWidget(student.admission_number)
        bounds = qr.getBounds()
        qw = bounds[2] - bounds[0]
        qh = bounds[3] - bounds[1]
        d = Drawing(qr_size, qr_size, transform=[qr_size / qw, 0, 0, qr_size / qh, 0, 0])
        d.add(qr)
        renderPDF.draw(d, c, qr_x, qr_y)
    except Exception:
        c.setFont('Helvetica', 5)
        c.drawCentredString(qr_x + qr_size / 2.0, qr_y + qr_size / 2.0, "QR ERROR")

    # QR Label badge
    c.setFont('Helvetica-Bold', 4.5)
    c.setFillColor(colors.HexColor('#1E3A8A'))
    c.drawCentredString(qr_x + qr_size / 2.0, qr_y - 0.08 * inch, "ATTENDANCE QR")

    # 6. Bottom Card Section: Barcode & Principal Sign
    # Code128 Barcode
    try:
        bc = code128.Code128(
            student.admission_number,
            barHeight=12,
            barWidth=0.58,
            humanReadable=False
        )
        bc.drawOn(c, x + 0.12 * inch, y + 0.14 * inch)
    except Exception:
        c.setFont('Helvetica', 6)
        c.drawString(x + 0.12 * inch, y + 0.14 * inch, student.admission_number)

    # Principal Signature Box on bottom-right
    sig_x = x + w - 1.15 * inch
    c.setStrokeColor(colors.HexColor('#94A3B8'))
    c.setLineWidth(0.5)
    c.line(sig_x, y + 0.18 * inch, x + w - 0.12 * inch, y + 0.18 * inch)
    c.setFillColor(colors.HexColor('#64748B'))
    c.setFont('Helvetica', 5)
    c.drawCentredString(sig_x + 0.5 * inch, y + 0.08 * inch, "Principal / Headmaster")

    # Session Validity badge at bottom
    if enrollment and enrollment.session:
        session_text = f"Valid: {enrollment.session.name}"
    else:
        session_text = "Official Student ID"
    c.setFont('Helvetica-Oblique', 4.5)
    c.setFillColor(colors.HexColor('#64748B'))
    c.drawString(x + 0.12 * inch, y + 0.05 * inch, session_text)

    c.restoreState()


def generate_single_id_card_pdf(student, session=None, school=None):
    """
    Generates a PDF file containing a single CR80 student ID card.
    """
    buffer = io.BytesIO()
    c = canvas.Canvas(buffer, pagesize=(CARD_WIDTH, CARD_HEIGHT))

    enrollment = None
    if session:
        enrollment = StudentEnrollment.objects.filter(student=student, session=session).first()
    if not enrollment:
        enrollment = StudentEnrollment.objects.filter(student=student, session__is_current=True).first() or student.enrollments.first()

    draw_id_card(c, 0, 0, student, enrollment, school)
    c.showPage()
    c.save()
    buffer.seek(0)
    return buffer.getvalue()


def generate_bulk_id_cards_pdf(enrollments, session=None, school=None):
    """
    Generates an A4 sheet layout with 8 cards per page (2 columns x 4 rows)
    complete with cut lines.
    """
    buffer = io.BytesIO()
    c = canvas.Canvas(buffer, pagesize=A4)
    page_w, page_h = A4

    cols = 2
    rows = 4
    margin_x = (page_w - (cols * CARD_WIDTH)) / 3.0
    margin_y = (page_h - (rows * CARD_HEIGHT)) / 5.0

    card_idx = 0
    for enr in enrollments:
        page_card_idx = card_idx % (cols * rows)
        if card_idx > 0 and page_card_idx == 0:
            c.showPage()

        col_i = page_card_idx % cols
        row_i = page_card_idx // cols

        card_x = margin_x + col_i * (CARD_WIDTH + margin_x)
        # In PDF coordinates, (0,0) is bottom-left
        card_y = page_h - ((row_i + 1) * CARD_HEIGHT + (row_i + 1) * margin_y)

        # Draw cut guideline (light dashed frame around card)
        c.saveState()
        c.setStrokeColor(colors.HexColor('#E2E8F0'))
        c.setLineWidth(0.5)
        c.setDash(2, 2)
        c.rect(card_x - 4, card_y - 4, CARD_WIDTH + 8, CARD_HEIGHT + 8)
        c.restoreState()

        draw_id_card(c, card_x, card_y, enr.student, enr, school)
        card_idx += 1

    c.showPage()
    c.save()
    buffer.seek(0)
    return buffer.getvalue()
