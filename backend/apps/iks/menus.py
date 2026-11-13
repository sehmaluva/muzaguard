"""Bilingual, grouped menus. No network operations in the menu engine.

USSD replays the complete Africa's Talking input, including back navigation.
WhatsApp uses a locked, persistent conversation and provider-id receipts.
"""
import hashlib
import uuid

from django.db import transaction
from django.utils import timezone

from apps.alerts.models import AlertRecipient
from apps.core.phone_crypto import hash_phone, require_e164
from .models import Indicator, MenuConversation, MenuReceipt
from .registry import CATALOGUE, GROUPS, MENU_INDICATORS


def profile(phone, channel):
    normalized = require_e164(phone)
    recipient = AlertRecipient.objects.filter(phone_hash=hash_phone(normalized)).first()
    existing = recipient is not None
    if recipient is None:
        # A language preference is NOT registration or consent to alerts.
        recipient = AlertRecipient(preferred_language='sn', registered_via=channel,
                                   is_active=False, registration_status=AlertRecipient.STATUS_IN_PROGRESS)
        recipient.set_phone(normalized)
        recipient.save()
    conversation, _ = MenuConversation.objects.get_or_create(
        recipient=recipient,
        defaults={'language_known': existing and recipient.registration_step != AlertRecipient.STEP_LANGUAGE},
    )
    return recipient, conversation


def strings(language):
    return CATALOGUE['text']['sn' if language == 'sn' else 'en']


def label(row, language, short=False):
    return row[('short_' if short else 'name_') + ('sn' if language == 'sn' else 'en')]


def signs(group):
    return [r for r in MENU_INDICATORS if r['category'] == group]


def group_label(group, language):
    return next(g['sn' if language == 'sn' else 'en'] for g in GROUPS if g['code'] == group)


def save_language(recipient, conversation, language):
    recipient.preferred_language = language
    recipient.save(update_fields=['preferred_language', 'updated_at'])
    conversation.language_known = True
    conversation.save(update_fields=['language_known', 'updated_at'])


def save_report(recipient, state, channel, language, message_id=''):
    from apps.alerts.trusted import channel_block_reason
    from apps.iks.services import ReportError

    blocked = channel_block_reason(recipient.phone_number)
    if blocked:
        raise ReportError(blocked)
    from .services import create_report
    indicator = Indicator.objects.get(code=state['code'], active=True)
    result = create_report(indicator=indicator, source=channel, confidence=state['confidence'],
                           phone=recipient.phone_number, language=language,
                           whatsapp_message_id=message_id or None,
                           reported_at=timezone.now())
    if result is None:
        raise RuntimeError('Report could not be saved')
    return result


def risk_text(language):
    from apps.forecasting.models import RiskAssessment
    t = strings(language)
    # Never present a stale assessment as "now" or trigger forecasts/SMS here.
    from datetime import timedelta
    from apps.monitoring.models import MonitoringNode
    from apps.alerts.site import PROJECT_WARD
    devices = MonitoringNode.objects.filter(is_simulated=False, ward=PROJECT_WARD).values_list('device_id', flat=True)
    row = RiskAssessment.objects.filter(device_id__in=devices, created_at__gte=timezone.now()-timedelta(minutes=15)).order_by('-created_at').first()
    if row is None or row.risk_level not in t['risk_labels']:
        return t['risk_unknown']
    return t['risk_current'].format(level=t['risk_labels'][row.risk_level])


def ussd_screen(state, language):
    t = strings(language); step = state.get('step', 'main')
    back = '\n0. ' + t['back']
    if step == 'main':
        return '\n'.join([t['main'], '1. '+t['report'], '2. '+t['risk'], '3. '+t['help'], '4. '+t['switch'], '0. '+t['exit']])
    if step == 'group':
        return t['groups']+'\n'+'\n'.join(f"{i}. {group_label(g['code'], language)}" for i,g in enumerate(GROUPS,1))+back
    if step == 'sign':
        return '\n'.join(f'{i}. {label(r, language, True)}' for i,r in enumerate(signs(state['group']),1))+back
    if step == 'confidence':
        return t['confidence']+'\n'+'\n'.join(f'{i}. {v}' for i,v in enumerate(t['levels'],1))+back
    if step == 'confirm':
        row = next(r for r in MENU_INDICATORS if r['code'] == state['code'])
        return f"{t['confirm']}\n{label(row, language, True)} ({state['confidence']}/5)\n1. {t['yes']}\n2. {t['no']}"+back
    if step == 'help': return t['help_text']+back
    if step == 'risk': return risk_text(language)+back
    return t['goodbye']


@transaction.atomic
def ussd_turn(text, phone, session_id=''):
    recipient, conv = profile(phone, 'ussd')
    conv = MenuConversation.objects.select_for_update().get(pk=conv.pk)
    recipient.refresh_from_db(fields=['preferred_language'])
    if not conv.language_known:
        save_language(recipient, conv, 'sn')
    if not text or not conv.ussd_token or (session_id and session_id != conv.ussd_session_id):
        conv.ussd_language = recipient.preferred_language
        conv.ussd_session_id = session_id
        conv.ussd_token = uuid.uuid4().hex
        conv.save()
    language = conv.ussd_language or recipient.preferred_language
    state = {'step':'main'}
    for token in text.split('*') if text else []:
        step = state['step']
        if token == '0':
            state = dict(state, step={'main':'exit','group':'main','sign':'group','confidence':'sign','confirm':'confidence','help':'main','risk':'main'}.get(step,'main'))
        elif step == 'main':
            if token == '4': language = 'en' if language == 'sn' else 'sn'
            else: state = {'step':{'1':'group','2':'risk','3':'help'}.get(token,'main')}
        elif step == 'group' and token in ('1','2','3','4','5'):
            state = {'step':'sign','group':GROUPS[int(token)-1]['code']}
        elif step == 'sign' and token.isdigit() and 1 <= int(token) <= len(signs(state['group'])):
            state.update(step='confidence',code=signs(state['group'])[int(token)-1]['code'])
        elif step == 'confidence' and token in ('1','2','3','4','5'):
            state.update(step='confirm',confidence=int(token))
        elif step == 'confirm':
            if token == '1': state['step']='send'
            elif token == '2': state={'step':'group'}
        elif step in ('send','exit'): break
    if language != recipient.preferred_language:
        save_language(recipient, conv, language)
    if state['step'] == 'send':
        key = 'ussd:'+hashlib.sha256(conv.ussd_token.encode()).hexdigest()
        _, created = MenuReceipt.objects.get_or_create(key=key)
        if created:
            try:
                save_report(recipient, state, 'ussd', language)
            except Exception as exc:
                return 'END ' + str(getattr(exc, 'message', exc))
        return 'END '+strings(language)['thanks']
    body = ussd_screen(state,language)
    # Never truncate or silently hide options; tests check every reachable screen.
    prefix = 'END ' if state['step']=='exit' else 'CON '
    if len(prefix+body)>160: raise ValueError('USSD screen exceeds 160 characters')
    return prefix+body


def buttons(body, rows):
    return {'type':'button','body':{'text':body},'action':{'buttons':[
        {'type':'reply','reply':{'id':key,'title':title}} for key,title in rows]}}


def listing(body, rows, t):
    return {'type':'list','body':{'text':body},'action':{'button':t['choose'],
        'sections':[{'title':t['section'],'rows':rows}]}}


def wa_screen(state, language):
    t=strings(language);step=state.get('step','main')
    if step=='language':
        return buttons('English / ChiShona',[('lang:en','English'),('lang:sn','ChiShona')])
    if step=='main':
        return listing(t['main'],[{'id':'main:'+k,'title':t[k]} for k in ('report','risk','help','language')],t)
    if step=='group':
        return listing(t['groups'],[{'id':'group:'+g['code'],'title':group_label(g['code'],language)} for g in GROUPS],t)
    if step=='sign':
        return listing(t['signs'],[{'id':'sign:'+r['code'],'title':label(r,language,True),
                        'description':label(r,language)} for r in signs(state['group'])],t)
    if step=='confidence':
        return listing(t['confidence'],[{'id':f'confidence:{i}','title':f'{i}. {v}'} for i,v in enumerate(t['levels'],1)],t)
    if step=='confirm':
        row=next(r for r in MENU_INDICATORS if r['code']==state['code'])
        return buttons(f"{t['confirm']}\n{label(row,language)}\n{state['confidence']}/5",
                       [('confirm:'+k,t[k]) for k in ('send','change','cancel')])
    return wa_screen({'step':'main'},language)


@transaction.atomic
def whatsapp_turn(phone, text, message_id=''):
    recipient,conv=profile(phone,'whatsapp')
    conv=MenuConversation.objects.select_for_update().get(pk=conv.pk)
    recipient.refresh_from_db(fields=['preferred_language'])
    if message_id:
        _,created=MenuReceipt.objects.get_or_create(key='wa:'+message_id)
        if not created: return None
    state=conv.state or {'step':'main'}
    language=recipient.preferred_language
    token=(text or '').strip().casefold()
    saved=False;reply=None
    switches={'english':'en','shona':'sn','chishona':'sn','lang:en':'en','lang:sn':'sn'}
    if token in switches:
        language=switches[token];save_language(recipient,conv,language)
        if state.get('step')=='language': state={'step':'main'}
    elif not conv.language_known:
        state={'step':'language'}
    elif token in ('menu','menyu'):
        state={'step':'main'}
    elif state.get('step')=='main' and token=='main:report':state={'step':'group'}
    elif state.get('step')=='main' and token in ('main:risk','main:help'):
        reply=risk_text(language) if token=='main:risk' else strings(language)['help_text']
        state={'step':'main'}
    elif state.get('step')=='main' and token=='main:language':state={'step':'language'}
    elif state.get('step')=='group' and token.startswith('group:') and token[6:] in [g['code'] for g in GROUPS]:
        state={'step':'sign','group':token[6:]}
    elif state.get('step')=='sign' and token.upper().removeprefix('SIGN:') in [r['code'] for r in signs(state['group'])]:
        state.update(step='confidence',code=token.split(':')[-1].upper())
    elif state.get('step')=='confidence' and token in [f'confidence:{i}' for i in range(1,6)]:
        state.update(step='confirm',confidence=int(token[-1]))
    elif state.get('step')=='confirm' and token=='confirm:send':
        try:
            save_report(recipient,state,'whatsapp',language,message_id)
        except Exception as exc:
            reply = str(getattr(exc, 'message', exc))
            state={'step':'main'}
        else:
            saved=True;reply=strings(language)['thanks'];state={'step':'main'}
    elif state.get('step')=='confirm' and token=='confirm:change':state={'step':'group'}
    elif token=='confirm:cancel':
        state={'step':'main'};reply=strings(language)['cancelled']
    else:state={'step':'main'}
    conv.state=state;conv.save(update_fields=['state','updated_at'])
    return {'reply':reply or wa_screen(state,language),'saved':saved,'action':'report' if saved else 'menu'}
