import re

import tldextract

# Bundled public suffix list only: never fetch it over the network.
# Private suffixes (github.io, herokuapp.com) count, so two apps hosted there
# stay separate companies instead of collapsing into the host.
_extract = tldextract.TLDExtract(suffix_list_urls=(), include_psl_private_domains=True)

DOMAIN_RE = re.compile(r"^[a-z0-9-]+(\.[a-z0-9-]+)+$")
# RFC 2606 reserves .example; the demo's fictional companies use it (slice
# 27c), and the public suffix list does not know it.
RESERVED_SUFFIX = ".example"


def clean_host(value: str) -> str:
    # "https://www.Acme.co.uk:443/about?x=1" -> "acme.co.uk"
    host = value.strip().lower()
    host = re.sub(r"^[a-z][a-z0-9+.-]*://", "", host)
    host = re.split(r"[/?#]", host, maxsplit=1)[0]
    host = host.rsplit("@", 1)[-1]
    host = host.split(":", 1)[0].rstrip(".")
    return host.removeprefix("www.")


def canonical_domain(value: str) -> str:
    # Registrable domain, so careers.acme.co.uk and www.acme.co.uk are one company.
    host = clean_host(value)
    if not DOMAIN_RE.match(host):
        raise ValueError("Not a valid domain")
    if host.endswith(RESERVED_SUFFIX):
        return ".".join(host.split(".")[-2:])
    domain = _extract(host).top_domain_under_public_suffix
    if not domain:
        raise ValueError("Not a valid domain")
    return domain


def domain_from_url(url: str) -> str | None:
    # For discovery: search results with odd URLs are skipped, not fatal.
    try:
        return canonical_domain(url)
    except ValueError:
        return None
