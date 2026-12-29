"""Composition of account and campaign workflows for the original Inside UI.

GPLv3 only, with the additional permission in LICENSE-EXCEPTION.
"""
import json
from pathlib import Path
import re

from datastar_py.django import DatastarResponse, ServerSentEventGenerator as SSE
from gravewright.accounts.client_ip import client_ip
from django.db.models import F
from django.http import JsonResponse
from django.shortcuts import render
from django.utils.http import url_has_allowed_host_and_scheme
from django.template.loader import render_to_string
from django.views.decorators.debug import sensitive_post_parameters
from django.views.decorators.http import require_GET, require_POST, require_http_methods

from gravewright.accounts import services as accounts
from gravewright.accounts.forms import AccountUpdateForm
from gravewright.accounts.models import UserPreference
from gravewright.accounts.views import MESSAGES as AUTH_TEXT, api_error, is_datastar, read_json
from gravewright.campaigns import services as campaigns
from gravewright.campaigns.catalog import list_rulesets
from gravewright.campaigns.models import Campaign, Membership, SessionPlan
from gravewright.campaigns.forms import CampaignForm
from gravewright.campaigns.views import authenticated, validate_campaign_form
from .responses import navigate

TEXT = json.loads(Path(__file__).with_name('inside_messages.json').read_text(encoding='utf-8'))
SECTIONS = {'theme', 'campaigns', 'profile', 'settings', 'privacy', 'systems', 'addons', 'marketplace', 'administration'}


def _configuration():
    from gravewright.administration.configuration import describe
    return describe()


def _campaign_row(campaign, user):
    """Add current campaign-local GM access only to the Inside presentation."""
    row = campaigns.public_campaign(campaign)
    row['can_manage'] = user.is_active and any(
        member.user_id == user.pk and member.role == Membership.Role.GM and member.user.is_active
        for member in campaign.memberships.all()
    )
    return row


def _recap(campaign, user, row):
    """Last session and, for GMs, the next one. Players get only a summary a GM chose to show them."""
    plans = SessionPlan.objects.filter(campaign=campaign)
    finished = plans.filter(status=SessionPlan.Status.COMPLETED).order_by('-completed_at', '-created_at')
    if not row['can_manage']:
        if not any(member.user_id == user.pk and member.role == Membership.Role.PLAYER for member in campaign.memberships.all()):
            return None
        finished = finished.filter(summary_public=True)
    last = finished.first()
    if last is None and not row['can_manage']:
        return None
    recap = {'gm': row['can_manage'], 'next': None, 'last': last and {
        'title': last.title, 'summary': last.summary,
        'date': (last.scheduled_for or (last.completed_at or last.created_at).date()).isoformat()}}
    if row['can_manage']:
        following = plans.filter(status=SessionPlan.Status.PLANNED).order_by(
            F('scheduled_for').asc(nulls_last=True), 'created_at').first()
        recap['next'] = following and {
            'title': following.title, 'date': following.scheduled_for and following.scheduled_for.isoformat()}
    return recap


def inside_response(request, *, section='campaigns', dialog='', campaign=None, form=None,
                    error='', notice='', temporary_code=''):
    if not request.user.is_authenticated:
        return navigate(request, '/login')
    if section == 'marketplace':
        section = 'addons'
    if section not in SECTIONS or (request.user.role != 'owner' and section in ('settings', 'privacy', 'systems', 'addons', 'marketplace', 'administration')):
        section = 'campaigns'
    rows = [_campaign_row(c, request.user) for c in Campaign.objects.visible_to(request.user).with_members()]
    query = request.GET.get('search', request.POST.get('_insideSearch', ''))
    system = request.GET.get('system', request.POST.get('_insideSystem', ''))
    visible = [row for row in rows if (not system or row['system'] == system) and
               query.strip().lower() in f"{row['name']} {row['description']}".lower()]
    selected = _campaign_row(campaign, request.user) if campaign else None
    rulesets = list_rulesets()
    dialog_rulesets = list(rulesets)
    if campaign and campaign.system and campaign.system not in {row['systemId'] for row in rulesets}:
        dialog_rulesets.append({'systemId': campaign.system, 'title': f'{campaign.system} (unavailable)'})
    if form:
        fields = {k: form.data.get(k, '') for k in ['name', 'description', 'system', 'image', 'code']}
    else:
        fields = {k: (selected or {}).get(k, '') or '' for k in ['name', 'description', 'system', 'image', 'code']}
        if not campaign:
            fields['system'] = rulesets[0]['systemId']
    from gravewright.administration.preferences import read as host_preferences
    from gravewright.modules.localization import for_request
    context = {
        'privacy_policy': host_preferences(for_request(request)['messages'])['privacy'] if section == 'privacy' else {},
        # Installation settings (owner only); the account form lives in Profile.
        'configuration': _configuration() if section == 'settings' else {},
        'host_app': host_preferences()['app'] if section == 'settings' else {},
        **TEXT, 'auth': AUTH_TEXT, 'user': request.user, 'owner': request.user.role == 'owner',
        'section': section, 'rows': rows, 'visible_rows': visible, 'rulesets': rulesets,
        'administration_tab': request.GET.get('tab', 'campaigns') if request.GET.get('tab') in {'campaigns', 'diagnostics', 'updates'} else 'campaigns',
        'dialog_rulesets': dialog_rulesets,
        'system_titles': {r['systemId']: r['title'] for r in rulesets},
        'search': query, 'system_filter': system,
        'dialog': dialog, 'selected': selected, 'fields': fields,
        'error': error, 'notice': notice, 'temporary_code': temporary_code,
        'recap': _recap(campaign, request.user, selected) if dialog == 'preview' else None,
        'ping_color': UserPreference.objects.filter(user=request.user).values_list('ping_color', flat=True).first() or '#f2c679',
    }
    from .localization import template_context
    context.update(template_context(request))
    if is_datastar(request):
        html = render_to_string('gravewright_web/inside/shell.html', context, request=request, using='jinja2')
        events = [SSE.patch_elements(html)]
        if section == 'profile' and notice:
            events.append(SSE.patch_signals({'_newPassword': '', '_currentPassword': '', '_confirmPassword': ''}))
        return DatastarResponse(iter(events))
    return render(request, 'gravewright_web/inside/page.html', context, using='jinja2')


@require_GET
def inside(request):
    joining = request.GET.get('join') == '1' and request.user.is_authenticated and request.user.role != 'owner'
    return inside_response(request, section=request.GET.get('section', 'campaigns'), dialog='join' if joining else '')


@require_GET
def dialog(request, mode, campaign_id=None):
    if not request.user.is_authenticated:
        return navigate(request, '/login')
    if mode not in {'create', 'edit', 'invite', 'remove', 'preview'}:
        return api_error(accounts.AuthError('invalid_input', 404))
    try:
        if mode == 'create' and request.user.role != 'owner':
            raise accounts.AuthError('owner_required', 403)
        campaign = campaigns.get_campaign(request.user, campaign_id, manage=mode != 'preview') if campaign_id else None
        if mode != 'create' and campaign is None:
            raise accounts.AuthError('container_not_found', 404)
        return inside_response(request, dialog=mode, campaign=campaign)
    except accounts.AuthError as error:
        return api_error(error)


@require_POST
def save_campaign(request, campaign_id=None):
    if not request.user.is_authenticated:
        return navigate(request, '/login')
    existing = None
    data = request.POST.dict()
    try:
        if campaign_id:
            existing = campaigns.get_campaign(request.user, campaign_id, manage=True)
        elif request.user.role != 'owner':
            raise accounts.AuthError('owner_required', 403)
        form = validate_campaign_form(data, request.FILES, instance=existing)
        campaigns.save_campaign(request.user, form, existing=existing)
    except accounts.AuthError as error:
        if error.status in (403, 404):
            return api_error(error)
        # A minimal bound form retains the submitted public fields, never secrets.
        return inside_response(request, dialog='edit' if existing else 'create', campaign=existing,
                               form=CampaignForm(data, instance=existing), error=AUTH_TEXT['errors'].get(error.code, AUTH_TEXT['errors']['request_failed']))
    return inside_response(request)


@require_POST
def issue_code(request, campaign_id, kind):
    if not request.user.is_authenticated:
        return navigate(request, '/login')
    try:
        issued = campaigns.issue_code(request.user, campaign_id, kind)
        campaign = campaigns.get_campaign(request.user, campaign_id, manage=True)
        return inside_response(request, dialog=kind, campaign=campaign, temporary_code=issued['code'])
    except accounts.AuthError as error:
        return api_error(error)


@require_POST
def remove(request, campaign_id):
    if not request.user.is_authenticated:
        return navigate(request, '/login')
    try:
        campaigns.delete_campaign(request.user, campaign_id, request.POST.get('code', ''))
    except accounts.AuthError as error:
        if error.status in (403, 404):
            return api_error(error)
        return inside_response(request, dialog='remove', campaign=campaigns.get_campaign(request.user, campaign_id),
                               temporary_code=request.POST.get('display_code', ''),
                               error=AUTH_TEXT['errors'].get(error.code, AUTH_TEXT['errors']['request_failed']))
    return inside_response(request)


@require_POST
def join(request):
    if not request.user.is_authenticated:
        return navigate(request, '/login')
    try:
        campaigns.join_campaign(request.user, request.POST.get('code', ''), client_ip(request))
    except accounts.AuthError as error:
        response = inside_response(request, dialog='join', error=AUTH_TEXT['errors'].get(error.code, AUTH_TEXT['errors']['request_failed']))
        if error.retry_after:
            response['Retry-After'] = str(error.retry_after)
        return response
    return inside_response(request)


@sensitive_post_parameters('currentPassword', 'newPassword', 'confirmPassword')
@require_POST
def save_account(request):
    if not request.user.is_authenticated:
        return navigate(request, '/login')
    data = request.POST.dict()
    new_password = data.get('newPassword', '')
    if new_password != data.get('confirmPassword', ''):
        return inside_response(request, section='profile', error='The new passwords do not match.')
    try:
        accounts.reserve_attempt(request)
        if 'email' in data and not data['email'].strip():
            raise accounts.AuthError('invalid_email')
        form = AccountUpdateForm(data)
        if not form.is_valid():
            raise accounts.AuthError('invalid_email' if 'email' in form.errors else 'invalid_input')
        accounts.update_account(request, form.cleaned_data, change_password=bool(new_password))
    except accounts.AuthError as error:
        message = ('The current password is incorrect.' if error.code == 'invalid_credentials'
                   else AUTH_TEXT['errors'].get(error.code, 'Could not save the account. Check your entries and try again.'))
        return inside_response(request, section='profile', error=message)
    message = 'Account saved. Other sessions have been signed out.' if new_password else 'Profile saved.'
    return inside_response(request, section='profile', notice=message)


@require_http_methods(['GET', 'POST'])
@authenticated
def preferences(request):
    if request.method == 'POST':
        data = request.POST.dict() if is_datastar(request) else read_json(request)
        color = data.get('pingColor')
        if not isinstance(color, str) or not re.fullmatch(r'#[0-9a-fA-F]{6}', color):
            raise accounts.AuthError('invalid_ping_color')
        UserPreference.objects.update_or_create(user=request.user, defaults={'ping_color': color.lower()})
        from gravewright.maps.audience import color_changed
        color_changed(request.user.pk)
        if is_datastar(request):
            return DatastarResponse(SSE.patch_signals({'_pingNotice': 'Color saved for your account.'}))
    color = UserPreference.objects.filter(user=request.user).values_list('ping_color', flat=True).first() or '#f2c679'
    return JsonResponse({'pingColor': color})


@require_POST
@authenticated
def language(request):
    from django.conf import settings
    from gravewright.modules.localization import catalogs
    locale = request.POST.get('locale', '')
    available = catalogs()
    if len(available) < 2 or locale not in available:
        return api_error(accounts.AuthError('invalid_locale'))
    UserPreference.objects.update_or_create(user=request.user, defaults={'locale': locale})
    destination = request.POST.get('next', '')
    if not url_has_allowed_host_and_scheme(destination, allowed_hosts={request.get_host()}, require_https=request.is_secure()):
        destination = '/inside?section=profile'
    response = (JsonResponse({'locale': locale}) if request.headers.get('Accept') == 'application/json'
                else navigate(request, destination))
    response.set_signed_cookie('gravewright-language', locale, max_age=365 * 24 * 3600,
                               secure=settings.SESSION_COOKIE_SECURE, httponly=True, samesite='Strict')
    return response
