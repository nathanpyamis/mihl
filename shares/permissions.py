from accounts.permissions import _role_required

# Reviewers and the Board can see every share application. Only the Board decides.
share_viewer_required = _role_required(lambda u: u.is_reviewer or u.is_board)
share_decider_required = _role_required(lambda u: u.is_board)


def can_view(user, share):
    return share.applicant_id == user.pk or user.is_reviewer or user.is_board
