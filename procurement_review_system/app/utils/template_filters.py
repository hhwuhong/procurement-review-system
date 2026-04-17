from markupsafe import Markup


def nl2br(value):
    if not value:
        return ""
    return Markup("<br>".join(str(value).splitlines()))


def register_template_filters(app):
    app.jinja_env.filters["nl2br"] = nl2br
