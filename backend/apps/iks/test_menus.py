import importlib
import json
from datetime import timedelta
from unittest.mock import patch

from django.apps import apps
from django.db import connection
from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from apps.alerts.models import AlertRecipient
from apps.forecasting.decision import apply_corroboration
from .menus import profile, ussd_turn, whatsapp_turn, ussd_screen, wa_screen
from .models import Indicator, IksReport
from .registry import GROUPS, MENU_INDICATORS
from .services import seed_indicators, corroboration, sign_whatsapp_body

PHONE = '+263771234567'


class GroupedMenuTests(TestCase):
    def setUp(self):
        seed_indicators()

    def english(self):
        whatsapp_turn(PHONE, 'english')

    def test_catalogue_has_twenty_sourced_signs_in_five_groups(self):
        self.assertEqual(Indicator.objects.filter(active=True).count(),20)
        self.assertEqual(len(GROUPS),5)
        self.assertTrue(all(r['source_url'] and r['source_citation'] for r in MENU_INDICATORS))
        self.assertEqual([len([r for r in MENU_INDICATORS if r['category']==g['code']]) for g in GROUPS],[5,3,5,5,2])

    def test_ussd_new_phone_defaults_to_shona_without_language_prompt(self):
        screen=ussd_turn('',PHONE)
        self.assertIn('1. Taura chiratidzo',screen)
        self.assertNotIn('English / ChiShona',screen)
        p=AlertRecipient.objects.get(phone_number=PHONE)
        self.assertEqual(p.preferred_language,'sn')
        self.assertFalse(p.is_active)  # language is not consent to receive alerts
        self.assertIsNone(p.consent_at)

    def test_saved_profile_language_is_used_by_both_channels(self):
        p=AlertRecipient(preferred_language='en');p.set_phone(PHONE);p.save()
        self.assertIn('Report a sign',ussd_turn('',PHONE))
        self.assertEqual(whatsapp_turn(PHONE,'hello')['reply']['type'],'list')

    def test_chained_ussd_saves_only_on_confirmation_and_deduplicates(self):
        self.english()
        self.assertIn('Send report?',ussd_turn('1*1*1*5',PHONE,session_id='a'))
        self.assertEqual(IksReport.objects.count(),0)
        from apps.iks.trusted import grant_trusted_reporter
        grant_trusted_reporter(PHONE)
        end=ussd_turn('1*1*1*5*1',PHONE,session_id='a')
        self.assertTrue(end.startswith('END Thank you'))
        ussd_turn('1*1*1*5*1',PHONE,session_id='a')
        self.assertEqual(IksReport.objects.count(),1)
        r=IksReport.objects.get();self.assertEqual((r.indicator.code,r.group,r.confidence,r.source,r.language),('B1','birds',5,'ussd','en'))
        self.assertEqual(r.reporter_phone,PHONE)
        self.assertIsNotNone(r.reported_at)

    def test_new_ussd_session_can_report_same_sign_again(self):
        from apps.iks.trusted import grant_trusted_reporter
        grant_trusted_reporter(PHONE)
        ussd_turn('1*1*1*5*1',PHONE,session_id='a')
        ussd_turn('1*1*1*5*1',PHONE,session_id='b')
        self.assertEqual(IksReport.objects.count(),2)

    def test_ussd_back_replays_correctly(self):
        self.english()
        self.assertIn('What did you see?',ussd_turn('1*1*0',PHONE))
        self.assertIn('How sure are you?',ussd_turn('1*1*1*5*0',PHONE))
        self.assertTrue(ussd_turn('0',PHONE).startswith('END'))

    def test_language_switch_does_not_toggle_again_on_replay(self):
        self.english()
        ussd_turn('',PHONE,session_id='a')
        self.assertIn('Taura chiratidzo',ussd_turn('4',PHONE,session_id='a'))
        self.assertIn('Waona chii?',ussd_turn('4*1',PHONE,session_id='a'))
        self.assertEqual(AlertRecipient.objects.get(phone_number=PHONE).preferred_language,'sn')
        self.assertIn('Taura chiratidzo',whatsapp_turn(PHONE,'menyu')['reply']['action']['sections'][0]['rows'][0]['title'])

    def test_every_ussd_screen_fits_160_in_both_languages(self):
        for lang in ('en','sn'):
            states=[{'step':'main'},{'step':'group'},{'step':'help'},{'step':'risk'}]
            for g in GROUPS:
                states.append({'step':'sign','group':g['code']})
            for row in MENU_INDICATORS:
                states += [{'step':'confidence','code':row['code']}, {'step':'confirm','code':row['code'],'confidence':5}]
            for state in states:
                with self.subTest(language=lang,state=state):self.assertLessEqual(len('CON '+ussd_screen(state,lang)),160)

    def test_whatsapp_unknown_user_gets_reply_buttons_then_language_is_shared(self):
        reply=whatsapp_turn(PHONE,'hello','first')['reply']
        self.assertEqual(reply['type'],'button')
        self.assertEqual([b['reply']['title'] for b in reply['action']['buttons']],['English','ChiShona'])
        reply=whatsapp_turn(PHONE,'lang:en','language')['reply']
        self.assertEqual(reply['type'],'list')
        self.assertIn('Report a sign',ussd_turn('',PHONE))

    def test_whatsapp_full_flow_saves_same_shape_and_ignores_retry(self):
        from apps.iks.trusted import grant_trusted_reporter
        grant_trusted_reporter(PHONE)
        for i,token in enumerate(['lang:sn','main:report','group:river','sign:R2','confidence:3']):
            result=whatsapp_turn(PHONE,token,str(i))
        self.assertEqual(result['reply']['type'],'button')
        result=whatsapp_turn(PHONE,'confirm:send','final')
        self.assertTrue(result['saved']);self.assertIn('Maita basa',result['reply'])
        self.assertIsNone(whatsapp_turn(PHONE,'confirm:send','final'))
        r=IksReport.objects.get();self.assertEqual((r.indicator.code,r.group,r.confidence,r.source,r.language),('R2','river',3,'whatsapp','sn'))
        self.assertEqual(r.reporter_phone,PHONE)

    def test_whatsapp_change_cancel_unknown_and_menu(self):
        self.english()
        for token in ['main:report','group:birds','sign:B1','confidence:4']:
            whatsapp_turn(PHONE,token)
        self.assertEqual(whatsapp_turn(PHONE,'confirm:change')['reply']['body']['text'],'What did you see?')
        self.assertIn('cancelled',whatsapp_turn(PHONE,'confirm:cancel')['reply'])
        self.assertEqual(whatsapp_turn(PHONE,'nonsense')['reply']['body']['text'],'MuzaGuard')
        self.assertEqual(whatsapp_turn(PHONE,'menyu')['reply']['type'],'list')
        self.assertEqual(IksReport.objects.count(),0)

    def test_whatsapp_switches_language_at_current_step(self):
        self.english();whatsapp_turn(PHONE,'main:report');whatsapp_turn(PHONE,'group:plants')
        reply=whatsapp_turn(PHONE,'shona')['reply']
        self.assertEqual(reply['body']['text'],'Sarudza chiratidzo')
        self.assertIn('Hwakwa',reply['action']['sections'][0]['rows'][0]['title'])
        self.assertEqual(whatsapp_turn(PHONE,'english')['reply']['body']['text'],'Choose a sign')

    def test_whatsapp_list_limits(self):
        for lang in ('en','sn'):
            for group in GROUPS:
                payload=wa_screen({'step':'sign','group':group['code']},lang)
                rows=payload['action']['sections'][0]['rows']
                self.assertLessEqual(len(rows),10)
                for row in rows:
                    self.assertLessEqual(len(row['title']),24)
                    self.assertLessEqual(len(row['description']),72)

    def test_data_migration_keeps_protected_old_reports_but_retires_signs(self):
        from .services import create_report
        old=Indicator.objects.get(code='river_muddy')
        old.active=True;old.save()
        r=create_report(indicator=old,source='ussd',confidence=5,phone=PHONE)
        migration=importlib.import_module('apps.iks.migrations.0011_real_indicator_catalogue')
        from types import SimpleNamespace
        migration.seed(apps,SimpleNamespace(connection=connection))
        r.refresh_from_db();old.refresh_from_db()
        self.assertEqual(r.indicator_id,old.pk);self.assertFalse(old.active)
        self.assertEqual(corroboration()['report_count'],0)

    def test_two_distinct_phones_plus_rising_water_raise_exactly_one_step(self):
        from .services import create_report
        sign=Indicator.objects.get(code='I1')
        for phone in [PHONE,PHONE,'+263772345678']:
            create_report(indicator=sign,source='ussd',confidence=3,phone=phone)
        summary=corroboration();self.assertEqual(summary['qualifying_reporter_count'],2)
        self.assertEqual(apply_corroboration('normal',0.1,summary)[:3],('moderate','raised',True))
        self.assertEqual(apply_corroboration('moderate',0.3,summary)[0],'high')
        self.assertEqual(apply_corroboration('normal',0,summary)[0],'normal')
        self.assertIsNone(apply_corroboration(None,0.1,summary)[0])
        self.assertEqual(apply_corroboration('high',1,summary)[0],'high')

    def test_low_confidence_old_and_future_reports_do_not_qualify(self):
        from .services import create_report
        sign=Indicator.objects.get(code='I1')
        for conf,at in [(2,timezone.now()),(5,timezone.now()-timedelta(hours=13)),(5,timezone.now()+timedelta(hours=1))]:
            create_report(indicator=sign,source='whatsapp',confidence=conf,phone=PHONE,reported_at=at)
        self.assertEqual(corroboration()['qualifying_reporter_count'],0)

    @override_settings(WHATSAPP_APP_SECRET='menu-test',DEBUG=False)
    @patch('apps.iks.views.get_whatsapp_client')
    def test_meta_interactive_reply_is_parsed_and_sent_as_interactive(self, client_factory):
        envelope={'entry':[{'changes':[{'value':{'messages':[{'from':PHONE.lstrip('+'),'id':'wamid.menu','type':'interactive','interactive':{'button_reply':{'id':'lang:en','title':'English'}}}]}}]}]}
        raw=json.dumps(envelope).encode()
        response=APIClient().post('/api/iks/whatsapp/',raw,content_type='application/json',HTTP_X_HUB_SIGNATURE_256=sign_whatsapp_body(raw,'menu-test'))
        self.assertEqual(response.status_code,200)
        client_factory.return_value.send_interactive.assert_called_once()
        payload=client_factory.return_value.send_interactive.call_args.args[1]
        self.assertEqual(payload['type'],'list')
