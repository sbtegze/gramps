# there are no shortcuts on the command line
if uistate:
    register(
        GENERAL,
        id="Bookmark Shortcuts",
        name=_("Bookmark Shortcuts"),
        description=_("Keyboard shortcuts to go to, add and remove bookmarks"),
        version="1.0.0",
        gramps_target_version="6.1",
        status=STABLE,
        fname="bookmarkshortcuts.py",
        authors=["sbtegze"],
        load_on_reg=True,
    )
