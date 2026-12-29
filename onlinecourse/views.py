
from django.shortcuts import render, get_object_or_404, redirect
from django.http import HttpResponseRedirect
from django.urls import reverse
from django.views import generic
from django.contrib.auth import login, logout, authenticate
from django.contrib.auth.decorators import login_required
from django.contrib.auth.models import User

from .models import Course, Enrollment, Question, Choice, Submission

import logging

# Get an instance of a logger
logger = logging.getLogger(__name__)


# Registration View
def registration_request(request):
    context = {}

    if request.method == 'GET':
        return render(
            request,
            'onlinecourse/user_registration_bootstrap.html',
            context
        )

    elif request.method == 'POST':
        username = request.POST['username']
        password = request.POST['psw']
        first_name = request.POST['firstname']
        last_name = request.POST['lastname']

        user_exist = False

        try:
            User.objects.get(username=username)
            user_exist = True
        except User.DoesNotExist:
            logger.info("New user registration")

        if not user_exist:
            user = User.objects.create_user(
                username=username,
                first_name=first_name,
                last_name=last_name,
                password=password
            )

            login(request, user)

            return redirect("onlinecourse:index")

        else:
            context['message'] = "User already exists."

            return render(
                request,
                'onlinecourse/user_registration_bootstrap.html',
                context
            )


# Login View
def login_request(request):
    context = {}

    if request.method == "POST":
        username = request.POST['username']
        password = request.POST['psw']

        user = authenticate(
            username=username,
            password=password
        )

        if user is not None:
            login(request, user)
            return redirect('onlinecourse:index')

        else:
            context['message'] = "Invalid username or password."

            return render(
                request,
                'onlinecourse/user_login_bootstrap.html',
                context
            )

    else:
        return render(
            request,
            'onlinecourse/user_login_bootstrap.html',
            context
        )


# Logout View
def logout_request(request):
    logout(request)
    return redirect('onlinecourse:index')


# Check Enrollment
def check_if_enrolled(user, course):
    is_enrolled = False

    if user.id is not None:
        num_results = Enrollment.objects.filter(
            user=user,
            course=course
        ).count()

        if num_results > 0:
            is_enrolled = True

    return is_enrolled


# Course List View
class CourseListView(generic.ListView):
    template_name = 'onlinecourse/course_list_bootstrap.html'
    context_object_name = 'course_list'

    def get_queryset(self):
        user = self.request.user

        courses = Course.objects.order_by(
            '-total_enrollment'
        )[:10]

        for course in courses:
            if user.is_authenticated:
                course.is_enrolled = check_if_enrolled(
                    user,
                    course
                )

        return courses


# Course Detail View
class CourseDetailView(generic.DetailView):
    model = Course
    template_name = 'onlinecourse/course_detail_bootstrap.html'


# Enroll View
def enroll(request, course_id):
    course = get_object_or_404(
        Course,
        pk=course_id
    )

    user = request.user

    is_enrolled = check_if_enrolled(
        user,
        course
    )

    if not is_enrolled and user.is_authenticated:
        Enrollment.objects.create(
            user=user,
            course=course,
            mode='honor'
        )

        course.total_enrollment += 1
        course.save()

    return HttpResponseRedirect(
        reverse(
            viewname='onlinecourse:course_details',
            args=(course.id,)
        )
    )


# Extract Selected Answers
def extract_answers(request):
    submitted_answers = []

    for key in request.POST:
        if key.startswith('choice_'):
            for value in request.POST.getlist(key):
                try:
                    submitted_answers.append(int(value))
                except (ValueError, TypeError):
                    continue

    return submitted_answers


# Submit Exam View
@login_required
def submit(request, course_id):

    if request.method != 'POST':
        return redirect(
            'onlinecourse:course_details',
            pk=course_id
        )

    course = get_object_or_404(
        Course,
        pk=course_id
    )

    # Get enrollment for the current user
    enrollment = get_object_or_404(
        Enrollment,
        user=request.user,
        course=course
    )

    # Create submission
    submission = Submission.objects.create(
        enrollment=enrollment
    )

    # Extract selected answers
    selected_ids = extract_answers(request)

    # Get valid choices belonging to this course
    selected_choices = Choice.objects.filter(
        id__in=selected_ids,
        question__course=course
    )

    # Save selected choices
    submission.choices.set(selected_choices)

    # Redirect to results page
    return redirect(
        'onlinecourse:show_exam_result',
        course_id=course.id,
        submission_id=submission.id
    )


# Show Exam Result View
@login_required
def show_exam_result(request, course_id, submission_id):

    course = get_object_or_404(
        Course,
        pk=course_id
    )

    # Get submission belonging to the logged-in user
    submission = get_object_or_404(
        Submission,
        pk=submission_id,
        enrollment__user=request.user,
        enrollment__course=course
    )

    # Get selected choice IDs
    selected_ids = set(
        submission.choices.values_list(
            'id',
            flat=True
        )
    )

    # Calculate exam score
    total_grade = 0
    earned_grade = 0

    question_results = []

    questions = course.question_set.prefetch_related(
        'choice_set'
    ).all()

    for question in questions:

        total_grade += question.grade

        # Correct answer IDs
        correct_ids = set(
            question.choice_set.filter(
                is_correct=True
            ).values_list(
                'id',
                flat=True
            )
        )

        # All choice IDs for this question
        question_choice_ids = set(
            question.choice_set.values_list(
                'id',
                flat=True
            )
        )

        # Selected answers for this question
        question_selected_ids = (
            selected_ids.intersection(question_choice_ids)
        )

        # Check whether all correct answers were selected
        is_correct = (
            bool(correct_ids)
            and question_selected_ids == correct_ids
        )

        if is_correct:
            earned_grade += question.grade

        question_results.append({
            'question': question,
            'choices': question.choice_set.all(),
            'selected_ids': question_selected_ids,
            'correct_ids': correct_ids,
            'is_correct': is_correct,
            'grade': question.grade
        })

    # Calculate percentage
    percentage = (
        (earned_grade / total_grade) * 100
        if total_grade > 0 else 0
    )

    # Passing score is 50 percent
    passed = percentage >= 50

    context = {
        'course': course,
        'submission': submission,
        'question_results': question_results,
        'grade': earned_grade,
        'total_grade': total_grade,
        'percentage': percentage,
        'passed': passed
    }

    return render(
        request,
        'onlinecourse/course_result_bootstrap.html',
        context
    )
