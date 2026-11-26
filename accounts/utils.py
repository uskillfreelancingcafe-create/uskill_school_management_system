import secrets


def generate_random_password(length=8):
    """
    Generates a secure, human-friendly random password.
    Excludes ambiguous characters (0, O, 1, l, I) to ensure legibility when printed on paper slips or screens.
    Guarantees at least 1 uppercase letter, 1 lowercase letter, and 1 digit.
    e.g. 'k7M2p4X9'
    """
    chars_upper = "ABCDEFGHJKLMNPQRSTUVWXYZ"
    chars_lower = "abcdefghjkmnpqrstuvwxyz"
    chars_digits = "23456789"
    all_chars = chars_upper + chars_lower + chars_digits

    pwd = [
        secrets.choice(chars_upper),
        secrets.choice(chars_lower),
        secrets.choice(chars_digits),
    ]
    for _ in range(max(length - 3, 1)):
        pwd.append(secrets.choice(all_chars))

    secrets.SystemRandom().shuffle(pwd)
    return "".join(pwd[:length])
