register(
    REPORT,
    id="descend_genogram",
    name=_("Descendant Genogram"),
    description=_(
        "Produces a traditional top-down descendant tree with couples side by side"
    ),
    version="1.0.0",
    gramps_target_version="6.1",
    status=STABLE,
    fname="descendantgenogram.py",
    authors=["sbtegze"],
    category=CATEGORY_DRAW,
    reportclass="DescendantGenogram",
    optionclass="DescendantGenogramOptions",
    report_modes=[REPORT_MODE_GUI, REPORT_MODE_CLI],
)
