"""Citation extraction and resolution (PRD §5)."""

EXTRACTOR_VERSION = "citations-7"  # stamped on every row; bump when parsing or Resolution rules change

# Pattern Treatment labels and Resolution methods. The migrations' CHECKs list the same values.
LABELS = ("followed", "distinguished", "doubted", "overruled", "neutral")
METHODS = ("string", "parallel", "crosswalk", "name", "supra", "short_name")
