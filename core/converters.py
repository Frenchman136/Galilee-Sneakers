class CountryConverter:
    """Matches a two-letter country code in the URL (ug, ke ...). The middleware 404s unknown ones."""

    regex = "[a-z]{2}"

    def to_python(self, value):
        return value

    def to_url(self, value):
        return value
