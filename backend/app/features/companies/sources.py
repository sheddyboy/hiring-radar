"""Sites that never count as the source of a fact about a company."""

# Never sources for a fact: LinkedIn (its text is not ours to use), Tavily's
# aggregated profiles (no primary source behind them; Tavily was our search
# until slice 26d and its pages still turn up in results), people-data brokers
# (employee directories), funding databases (licensed data, coverage S2.07) and
# company-profile aggregators (second-hand, often stale).
# Excluded in the search and dropped again in code.
BLOCKED_DOMAINS = (
    "linkedin.com",
    "tavily.com",
    "leadiq.com",
    "zoominfo.com",
    "rocketreach.co",
    "apollo.io",
    "lusha.com",
    "signalhire.com",
    "contactout.com",
    "seamless.ai",
    "crunchbase.com",
    "tracxn.com",
    "pitchbook.com",
    "dealroom.co",
    "cbinsights.com",
    "clay.com",
    "owler.com",
    "craft.co",
    "growjo.com",
    "getlatka.com",
    # Exa's own people library (exa.ai/library/person/...): profiles of real
    # people that took role search slots (25 Nov review).
    "exa.ai",
)
