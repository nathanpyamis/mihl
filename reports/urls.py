from django.urls import path

from . import views

urlpatterns = [
    path("members/", views.members_directory, name="members_directory"),
    path("control/candidates/download/", views.ats_export, name="ats_export"),
    path("board/", views.board_overview, name="board_overview"),
    path("board/expenses/", views.expenses_list, name="expenses_list"),
    path("board/expenses/<int:pk>/receipt/", views.expense_receipt, name="expense_receipt"),
    path("board/report/new/", views.board_report_request, name="board_report_request"),
    path("board/report/status/", views.board_report_status, name="board_report_status"),
    path("board/report/<int:pk>/download/", views.board_report_download, name="board_report_download"),
]
