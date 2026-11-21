from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from .models import ClassLevel, Section, Subject, ClassSubject
from .forms import ClassLevelForm, SectionForm, SubjectForm, ClassSubjectForm
from students.models import StudentEnrollment

@login_required
def class_list(request):
    classes = ClassLevel.objects.prefetch_related('sections', 'class_subjects__subject').order_by('numeric_order')
    class_form = ClassLevelForm()
    section_form = SectionForm()

    if request.method == 'POST':
        action = request.POST.get('action')
        if action == 'add_class':
            class_form = ClassLevelForm(request.POST)
            if class_form.is_valid():
                class_form.save()
                messages.success(request, f"Class '{class_form.cleaned_data['name']}' created successfully!")
                return redirect('class_list')
        elif action == 'add_section':
            section_form = SectionForm(request.POST)
            if section_form.is_valid():
                sec = section_form.save()
                messages.success(request, f"Section '{sec.name}' added to {sec.class_level.name}!")
                return redirect('class_list')

    # Calculate student count per class for the current session
    class_data = []
    for cl in classes:
        student_count = StudentEnrollment.objects.filter(class_level=cl).count()
        class_data.append({
            'class_level': cl,
            'sections': cl.sections.all(),
            'subjects': cl.class_subjects.select_related('subject', 'teacher').all(),
            'student_count': student_count,
        })

    context = {
        'class_data': class_data,
        'class_form': class_form,
        'section_form': section_form,
    }
    return render(request, 'academics/class_list.html', context)


@login_required
def subject_list(request):
    subjects = Subject.objects.all().order_by('name')
    form = SubjectForm()

    if request.method == 'POST':
        form = SubjectForm(request.POST)
        if form.is_valid():
            sub = form.save()
            messages.success(request, f"Subject '{sub.name} ({sub.code})' added successfully!")
            return redirect('subject_list')

    context = {
        'subjects': subjects,
        'form': form,
    }
    return render(request, 'academics/subject_list.html', context)


@login_required
def subject_assignment_list(request):
    assignments = ClassSubject.objects.select_related('class_level', 'section', 'subject', 'teacher').order_by('class_level__numeric_order', 'subject__name')
    form = ClassSubjectForm()

    if request.method == 'POST':
        form = ClassSubjectForm(request.POST)
        if form.is_valid():
            cs = form.save()
            teacher_name = cs.teacher.get_full_name() or cs.teacher.username if cs.teacher else "Unassigned"
            messages.success(request, f"Assigned '{cs.subject.name}' ({cs.class_level.name}) to {teacher_name}!")
            return redirect('subject_assignment_list')

    context = {
        'assignments': assignments,
        'form': form,
    }
    return render(request, 'academics/assignment_list.html', context)


@login_required
def delete_assignment(request, assignment_id):
    assignment = get_object_or_404(ClassSubject, id=assignment_id)
    name = f"{assignment.class_level.name} - {assignment.subject.name}"
    assignment.delete()
    messages.success(request, f"Assignment for '{name}' was removed.")
    return redirect('subject_assignment_list')
