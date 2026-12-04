from .models import ClassLevel, Section


def get_class_sections_map(school=None):
    """Return a dict mapping str(class_level_id) -> [{'id': sec.id, 'name': sec.name}, ...]."""
    from core.models import get_tenant_school_filter

    classes = (
        ClassLevel.objects.filter(get_tenant_school_filter(school))
        .prefetch_related('sections')
        .order_by('numeric_order')
    )
    mapping = {}
    for cl in classes:
        mapping[str(cl.id)] = [
            {'id': sec.id, 'name': sec.name}
            for sec in sorted(cl.sections.all(), key=lambda s: s.name)
        ]
    return mapping


def configure_section_field(
    form,
    class_field_name='class_level',
    section_field_name='section',
    school=None,
    allow_cross_class=False,
):
    """
    Configure a form's Section ModelChoiceField to display only the section name
    (e.g. 'A', 'B') and scope options to the selected class level.
    """
    if section_field_name not in form.fields:
        return

    section_field = form.fields[section_field_name]
    section_field.label_from_instance = lambda obj: obj.name

    from core.models import get_tenant_school_filter

    classes_qs = ClassLevel.objects.filter(get_tenant_school_filter(school))

    class_id = None
    sec_val = None
    if form.is_bound:
        raw_cls = form.data.get(class_field_name)
        if raw_cls and str(raw_cls).isdigit():
            class_id = int(raw_cls)
        raw_sec = form.data.get(section_field_name)
        if raw_sec and str(raw_sec).isdigit():
            sec_val = int(raw_sec)
    else:
        val = form.initial.get(class_field_name)
        if val is not None:
            raw_cls = val.id if hasattr(val, 'id') else val
            if raw_cls and str(raw_cls).isdigit():
                class_id = int(raw_cls)
        elif getattr(form, 'instance', None) and getattr(form.instance, 'pk', None):
            inst_cls = getattr(form.instance, class_field_name, None)
            if inst_cls is not None:
                class_id = inst_cls.id if hasattr(inst_cls, 'id') else inst_cls

    if class_id:
        class_sections_qs = Section.objects.filter(
            class_level_id=class_id,
            class_level__in=classes_qs,
        ).order_by('name')
        if (
            allow_cross_class
            and form.is_bound
            and sec_val
            and not class_sections_qs.filter(id=sec_val).exists()
        ):
            section_field.queryset = Section.objects.filter(
                class_level__in=classes_qs
            ).order_by('name')
        else:
            section_field.queryset = class_sections_qs
    elif form.is_bound:
        section_field.queryset = Section.objects.filter(
            class_level__in=classes_qs
        ).order_by('name')
    else:
        section_field.queryset = Section.objects.none()
