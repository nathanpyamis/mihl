from django import forms, template

register = template.Library()

ICONS = {
    "full_name": "user", "business_name": "building", "contact_person": "user", "organisation_name": "building",
    "gender": "user", "investor_type": "user", "phone": "phone", "email": "mail",
    "date_of_birth": "calendar", "payment_date": "calendar",
    "address": "pin", "residential_address": "pin", "street_address": "pin", "postal_address": "mail",
    "father_village": "pin", "mother_village": "pin", "province": "pin",
    "course_category": "layers", "position_applied": "graduation", "highest_qualification": "graduation",
    "years_experience": "clock", "occupation": "briefcase", "nature_of_business": "briefcase",
    "ipa_number": "hash", "number_of_shares": "hash", "total_value": "coins", "investment_range": "coins",
    "source_of_funds": "coins", "doc_type": "file",
}


@register.filter
def icon_for(name):
    return ICONS.get(name, "file")


@register.filter
def widget_kind(field):
    widget = field.field.widget
    if isinstance(widget, forms.RadioSelect):
        return "radio"
    if isinstance(widget, forms.Select):
        return "select"
    if isinstance(widget, forms.Textarea):
        return "textarea"
    if isinstance(widget, forms.FileInput):
        return "file"
    return "input"
