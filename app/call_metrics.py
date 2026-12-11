"""Group native CALL activity types without inferring attendance or credit."""


def call_type_group(value):
    """Use the native type family; keep builds and missing/unknown types separate.

    Callers must supply the actual saved portal value, never an inferred label.
    """
    value = value if isinstance(value, str) else ''
    if value == 'Internal - Custom Demo Build':
        return 'build'
    for prefix, group in [('Internal - ', 'internal'),
                          ('Discovery - ', 'external'),
                          ('Solution Considerations - ', 'external'),
                          ('Business Considerations - ', 'external')]:
        if value.startswith(prefix) and value[len(prefix):].strip():
            return group
    return 'unclassified'
