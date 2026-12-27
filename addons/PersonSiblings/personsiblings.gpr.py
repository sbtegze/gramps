register(
    GRAMPLET,
    id="Person Siblings",
    name=_("Relatives", "gramplet"),
    description=_(
        "Gramplet showing the parents, spouses, children, siblings, cousins, aunts, "
        "uncles, nephews and nieces of a person"
    ),
    version="1.1.0",
    gramps_target_version="6.1",
    status=STABLE,
    fname="personsiblings.py",
    authors=["sbtegze"],
    height=200,
    gramplet="PersonSiblings",
    gramplet_title=_("Relatives", "gramplet"),
    navtypes=["Person"],
)
