from django.contrib.auth.decorators import permission_required
from django.urls import include, path, register_converter

from users.converters import TokenConverter
from users.views import (
    AcceptGroupInvitation,
    AcceptInvitation,
    ContactUsView,
    GroupDetail,
    InviteView,
    LeaveGroup,
    ProfileApiKey,
    ProfileFiles,
    ProfileGroupListCreate,
    ProfileInfos,
    ProfileInvitations,
    RemoveFromGroup,
    TransferGroupOwnership,
)

register_converter(TokenConverter, 'token')

urlpatterns = [
    path('', include('django.contrib.auth.urls')),
    path('profile/', ProfileInfos.as_view(), name='profile'),
    path('profile/apikey/', ProfileApiKey.as_view(), name='profile-api-key'),
    path('profile/files/', ProfileFiles.as_view(), name='profile-files'),
    path('profile/teams/', ProfileGroupListCreate.as_view(), name='profile-team-list'),
    path('profile/invitations/', ProfileInvitations.as_view(), name='profile-invites-list'),
    path('teams/<int:pk>/', GroupDetail.as_view(), name='team-detail'),
    path('teams/<int:pk>/remove/', RemoveFromGroup.as_view(), name='team-remove-user'),
    path('teams/<int:pk>/leave/', LeaveGroup.as_view(), name='team-leave'),
    path('teams/<int:pk>/transfer-ownership/',
         TransferGroupOwnership.as_view(),
         name='team-transfer-ownership'),
    path('invite/',
         permission_required('users.can_invite', raise_exception=True)(InviteView.as_view()),
         name='send-invitation'),
    path('accept/<token:token>/', AcceptInvitation.as_view(), name='accept-invitation'),
    path('accept/group/<token:slug>/', AcceptGroupInvitation.as_view(), name='accept-group-invitation'),
    path('contact/', ContactUsView.as_view(), name='contactus'),
]
