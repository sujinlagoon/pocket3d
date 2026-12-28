"""The public information explicitly editable in Studio."""

CONTACT_SECTIONS = (
    ("Business identity", ("legal_name", "business_address_line_1", "business_address_line_2",
                           "business_city", "business_state", "business_postal_code")),
    ("Customer support", ("support_email", "support_phone", "whatsapp_number", "business_hours", "contact_note")),
    ("Grievance officer", ("grievance_name", "grievance_designation", "grievance_email", "grievance_phone")),
)
PUBLIC_CONTACT_FIELDS = tuple(field for _, fields in CONTACT_SECTIONS for field in fields)
