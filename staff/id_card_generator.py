import io
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import inch
from reportlab.lib import colors
from reportlab.pdfgen import canvas
from reportlab.graphics.shapes import Drawing
from reportlab.graphics.barcode import code128
from reportlab.graphics.barcode.qr import QrCodeWidget
from reportlab.graphics import renderPDF
from reportlab.lib.utils import ImageReader

from core.models import SchoolSetting
from core.storage import open_image_for_reportlab
from students.id_card_generator import CARD_WIDTH, CARD_HEIGHT, get_student_qr_svg


def get_staff_qr_svg(employee_id, size=64):
    """Generates a clean inline SVG QR code string for a staff member's Employee ID."""
    return get_student_qr_svg(str(employee_id), size=size)


def draw_staff_id_card(c, x, y, staff, school=None):
    """
    Renders a single standard CR80 Staff ID Card onto the ReportLab canvas
    at origin coordinate (x, y).
    """
    if not school:
        school = SchoolSetting.objects.first() or SchoolSetting(
            school_name="EduManage International School",
            school_motto="Excellence in Education",
            phone="+1 (555) 019-2834"
        )

    w = CARD_WIDTH
    h = CARD_HEIGHT
    user = staff.user

    c.saveState()

    # 1. Card Outer Boundary
    c.setFillColor(colors.white)
    c.setStrokeColor(colors.HexColor('#CBD5E1'))
    c.setLineWidth(0.75)
    c.roundRect(x, y, w, h, 6, fill=1, stroke=1)

    # 2. Top Header Banner (Deep Slate Navy)
    banner_height = 0.44 * inch
    c.setFillColor(colors.HexColor('#0F172A'))
    c.rect(x, y + h - banner_height, w, banner_height, fill=1, stroke=0)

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

    text_x = (x + 0.48 * inch) if logo_drawn else (x + w / 2.0)
    c.setFillColor(colors.white)
    c.setFont('Helvetica-Bold', 8)
    if not logo_drawn:
        c.drawCentredString(text_x, y + h - 0.18 * inch, (school.school_name or '')[:36])
        c.setFont('Helvetica-Bold', 5.5)
        c.setFillColor(colors.HexColor('#34D399'))
        c.drawCentredString(text_x, y + h - 0.32 * inch, "OFFICIAL STAFF IDENTITY CARD")
    else:
        c.drawString(text_x, y + h - 0.18 * inch, (school.school_name or '')[:30])
        c.setFont('Helvetica-Bold', 5.5)
        c.setFillColor(colors.HexColor('#34D399'))
        c.drawString(text_x, y + h - 0.32 * inch, "OFFICIAL STAFF IDENTITY CARD")

    # Emerald accent stripe under header
    c.setFillColor(colors.HexColor('#10B981'))
    c.rect(x, y + h - banner_height - 1.5, w, 1.5, fill=1, stroke=0)

    # 3. Staff Photo Box (Left)
    photo_x = x + 0.12 * inch
    photo_y = y + 0.46 * inch
    photo_w = 0.80 * inch
    photo_h = 1.05 * inch

    c.setFillColor(colors.HexColor('#F1F5F9'))
    c.setStrokeColor(colors.HexColor('#94A3B8'))
    c.setLineWidth(0.5)
    c.roundRect(photo_x, photo_y, photo_w, photo_h, 3, fill=1, stroke=1)

    photo_drawn = False
    photo_buf = open_image_for_reportlab(getattr(user, 'profile_picture', None))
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
        initial = (user.first_name[:1] or user.username[:1] or 'S').upper()
        c.setFillColor(colors.HexColor('#475569'))
        c.setFont('Helvetica-Bold', 14)
        c.drawCentredString(photo_x + photo_w / 2.0, photo_y + photo_h / 2.0 - 5, initial)
        c.setFont('Helvetica', 5)
        c.drawCentredString(photo_x + photo_w / 2.0, photo_y + 0.1 * inch, "PHOTO")

    # 4. Staff Information Fields (Center)
    info_x = x + 0.98 * inch
    start_y = y + h - banner_height - 0.18 * inch

    full_name = (user.get_full_name() or user.username)[:22]
    c.setFillColor(colors.HexColor('#0F172A'))
    c.setFont('Helvetica-Bold', 8)
    c.drawString(info_x, start_y, full_name)

    c.setFont('Helvetica-Bold', 5.5)
    c.setFillColor(colors.HexColor('#475569'))
    val_x = info_x + 0.58 * inch

    c.drawString(info_x, start_y - 0.14 * inch, "Emp ID:")
    c.drawString(info_x, start_y - 0.28 * inch, "Designation:")
    c.drawString(info_x, start_y - 0.42 * inch, "Department:")
    c.drawString(info_x, start_y - 0.56 * inch, "Role:")
    c.drawString(info_x, start_y - 0.70 * inch, "Contact:")

    c.setFont('Helvetica', 5.5)
    c.setFillColor(colors.HexColor('#0F172A'))
    c.drawString(val_x, start_y - 0.14 * inch, str(staff.employee_id)[:15])

    desig_str = staff.designation.title if staff.designation else user.get_role_display()
    c.drawString(val_x, start_y - 0.28 * inch, desig_str[:16])

    dept_str = staff.department.name if staff.department else "General"
    c.drawString(val_x, start_y - 0.42 * inch, dept_str[:16])

    c.setFillColor(colors.HexColor('#047857'))
    c.drawString(val_x, start_y - 0.56 * inch, str(user.get_role_display())[:15])

    c.setFillColor(colors.HexColor('#0F172A'))
    phone_str = user.phone_number or staff.emergency_contact or getattr(school, 'phone', None) or "N/A"
    c.drawString(val_x, start_y - 0.70 * inch, str(phone_str)[:15])

    # 5. QR Code (Right)
    qr_size = 0.72 * inch
    qr_x = x + w - 0.84 * inch
    qr_y = y + 0.58 * inch

    c.setFillColor(colors.white)
    c.setStrokeColor(colors.HexColor('#E2E8F0'))
    c.setLineWidth(0.5)
    c.roundRect(qr_x - 3, qr_y - 3, qr_size + 6, qr_size + 6, 4, fill=1, stroke=1)

    try:
        qr = QrCodeWidget(str(staff.employee_id))
        bounds = qr.getBounds()
        qw = bounds[2] - bounds[0]
        qh = bounds[3] - bounds[1]
        d = Drawing(qr_size, qr_size, transform=[qr_size / qw, 0, 0, qr_size / qh, 0, 0])
        d.add(qr)
        renderPDF.draw(d, c, qr_x, qr_y)
    except Exception:
        c.setFont('Helvetica', 5)
        c.drawCentredString(qr_x + qr_size / 2.0, qr_y + qr_size / 2.0, "QR ERROR")

    c.setFont('Helvetica-Bold', 4.5)
    c.setFillColor(colors.HexColor('#047857'))
    c.drawCentredString(qr_x + qr_size / 2.0, qr_y - 0.08 * inch, "STAFF ID QR")

    # 6. Bottom Card Section: Barcode & Authority Signature
    try:
        bc = code128.Code128(
            str(staff.employee_id),
            barHeight=12,
            barWidth=0.58,
            humanReadable=False
        )
        bc.drawOn(c, x + 0.12 * inch, y + 0.14 * inch)
    except Exception:
        c.setFont('Helvetica', 6)
        c.drawString(x + 0.12 * inch, y + 0.14 * inch, str(staff.employee_id))

    sig_x = x + w - 1.15 * inch
    c.setStrokeColor(colors.HexColor('#94A3B8'))
    c.setLineWidth(0.5)
    c.line(sig_x, y + 0.18 * inch, x + w - 0.12 * inch, y + 0.18 * inch)
    c.setFillColor(colors.HexColor('#64748B'))
    c.setFont('Helvetica', 5)
    c.drawCentredString(sig_x + 0.5 * inch, y + 0.08 * inch, "Principal / Head")

    joined_text = (
        f"Joined: {staff.date_of_joining.strftime('%b %Y')}"
        if getattr(staff, 'date_of_joining', None)
        else "Official Staff ID"
    )
    c.setFont('Helvetica-Oblique', 4.5)
    c.setFillColor(colors.HexColor('#64748B'))
    c.drawString(x + 0.12 * inch, y + 0.05 * inch, joined_text)

    c.restoreState()


def generate_single_staff_id_card_pdf(staff, school=None):
    """Generates a CR80 PDF for a single StaffProfile."""
    buffer = io.BytesIO()
    c = canvas.Canvas(buffer, pagesize=(CARD_WIDTH, CARD_HEIGHT))
    draw_staff_id_card(c, 0, 0, staff, school=school)
    c.showPage()
    c.save()
    buffer.seek(0)
    return buffer.getvalue()


def generate_bulk_staff_id_cards_pdf(staff_list, school=None):
    """Generates an A4 sheet layout with 8 staff ID cards per page (2 cols x 4 rows)."""
    buffer = io.BytesIO()
    c = canvas.Canvas(buffer, pagesize=A4)
    page_w, page_h = A4

    cols = 2
    rows = 4
    margin_x = (page_w - (cols * CARD_WIDTH)) / 3.0
    margin_y = (page_h - (rows * CARD_HEIGHT)) / 5.0

    for card_idx, staff in enumerate(staff_list):
        page_card_idx = card_idx % (cols * rows)
        if card_idx > 0 and page_card_idx == 0:
            c.showPage()

        col_i = page_card_idx % cols
        row_i = page_card_idx // cols
        card_x = margin_x + col_i * (CARD_WIDTH + margin_x)
        card_y = page_h - ((row_i + 1) * CARD_HEIGHT + (row_i + 1) * margin_y)

        c.saveState()
        c.setStrokeColor(colors.HexColor('#E2E8F0'))
        c.setLineWidth(0.5)
        c.setDash(2, 2)
        c.rect(card_x - 4, card_y - 4, CARD_WIDTH + 8, CARD_HEIGHT + 8)
        c.restoreState()

        draw_staff_id_card(c, card_x, card_y, staff, school=school)

    c.showPage()
    c.save()
    buffer.seek(0)
    return buffer.getvalue()
