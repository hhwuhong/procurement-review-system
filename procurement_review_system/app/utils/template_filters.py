from markupsafe import Markup


def nl2br(value):
    if not value:
        return ""
    return Markup("<br>".join(str(value).splitlines()))


def project_code_for_list(value):
    if not value:
        return ""
    code = str(value).strip()
    digits = "".join(ch for ch in code if ch.isdigit())
    if len(code) <= 14:
        return code
    if digits:
        return digits
    return code


def register_template_filters(app):
    app.jinja_env.filters["nl2br"] = nl2br
    app.jinja_env.filters["project_code_for_list"] = project_code_for_list
