"""Frozen literature catalogue; preserve old reports and their protected links."""
from django.db import migrations

ROWS = [{'code': 'B1',
  'category': 'birds',
  'name_en': 'Storks circling (Nov-Dec)',
  'name_sn': 'Mashuramurove achitenderera (Nov-Dec)',
  'meaning_en': 'Migratory storks hovering overhead in November/December',
  'meaning_sn': 'Mashuramurove achitenderera (Nov-Dec)',
  'source_citation': 'Chanza, N. (2014) Indigenous knowledge and climate change: insights from '
                     'Muzarabani, Zimbabwe. PhD thesis. Nelson Mandela Metropolitan University. '
                     'Available at: https://hdl.handle.net/10948/2004305 (Accessed: 10 November '
                     '2026).',
  'source_url': 'https://hdl.handle.net/10948/2004305',
  'translation_draft': True},
 {'code': 'B2',
  'category': 'birds',
  'name_en': 'Rain bird calling nonstop',
  'name_sn': 'Shiri yemvura ichingorira',
  'meaning_en': 'Continuous calling and unsettled behaviour of the rain-making bird',
  'meaning_sn': 'Shiri yemvura ichingorira',
  'source_citation': 'Dube, E. and Munsaka, E. (2018) ‘The contribution of indigenous knowledge to '
                     'disaster risk reduction activities in Zimbabwe: A big call to '
                     'practitioners’, Jàmbá: Journal of Disaster Risk Studies, 10(1), a493. '
                     'Available at: https://doi.org/10.4102/jamba.v10i1.493 (Accessed: 10 November '
                     '2026).',
  'source_url': 'https://doi.org/10.4102/jamba.v10i1.493',
  'translation_draft': True},
 {'code': 'B3',
  'category': 'birds',
  'name_en': 'Many swallows arrive',
  'name_sn': 'Nyenganyenga dzauya dzakawanda',
  'meaning_en': 'Arrival of large numbers of swallows',
  'meaning_sn': 'Nyenganyenga dzauya dzakawanda',
  'source_citation': 'Motsumi, M.M. and Nemakonde, L.D. (2025) ‘Indigenous early warning '
                     'indicators for improving natural hazard predictions’, Jàmbá: Journal of '
                     'Disaster Risk Studies, 17(1), a1754. Available at: '
                     'https://doi.org/10.4102/jamba.v17i1.1754 (Accessed: 10 November 2026).',
  'source_url': 'https://doi.org/10.4102/jamba.v17i1.1754',
  'translation_draft': True},
 {'code': 'B4',
  'category': 'birds',
  'name_en': 'Weavers avoid valley reeds',
  'name_sn': 'Shiri dzinoruka dzarega tsanga dzemupata',
  'meaning_en': 'Southern masked weavers avoiding nesting among valley reeds',
  'meaning_sn': 'Shiri dzinoruka dzarega tsanga dzemupata',
  'source_citation': 'Motsumi, M.M. and Nemakonde, L.D. (2025) ‘Indigenous early warning '
                     'indicators for improving natural hazard predictions’, Jàmbá: Journal of '
                     'Disaster Risk Studies, 17(1), a1754. Available at: '
                     'https://doi.org/10.4102/jamba.v17i1.1754 (Accessed: 10 November 2026).',
  'source_url': 'https://doi.org/10.4102/jamba.v17i1.1754',
  'translation_draft': True},
 {'code': 'B5',
  'category': 'birds',
  'name_en': 'Black birds fly fast to hills',
  'name_sn': 'Shiri nhema dzichimhanyira kumakomo',
  'meaning_en': 'Groups of large black phanga birds flying fast towards the mountains',
  'meaning_sn': 'Shiri nhema dzichimhanyira kumakomo',
  'source_citation': 'Bucherie, A., Werner, M., van den Homberg, M. and Tembo, S. (2022) ‘Flash '
                     'flood warnings in context: combining local knowledge and large-scale '
                     'hydro-meteorological patterns’, Natural Hazards and Earth System Sciences, '
                     '22(2), pp. 461–480. Available at: https://doi.org/10.5194/nhess-22-461-2022 '
                     '(Accessed: 10 November 2026).',
  'source_url': 'https://nhess.copernicus.org/articles/22/461/2022/',
  'translation_draft': True},
 {'code': 'I1',
  'category': 'insects',
  'name_en': 'Ants on the move',
  'name_sn': 'Masvosve achifamba',
  'meaning_en': 'Ant movements',
  'meaning_sn': 'Masvosve achifamba',
  'source_citation': 'Bucherie, A., Werner, M., van den Homberg, M. and Tembo, S. (2022) ‘Flash '
                     'flood warnings in context: combining local knowledge and large-scale '
                     'hydro-meteorological patterns’, Natural Hazards and Earth System Sciences, '
                     '22(2), pp. 461–480. Available at: https://doi.org/10.5194/nhess-22-461-2022 '
                     '(Accessed: 10 November 2026).',
  'source_url': 'https://nhess.copernicus.org/articles/22/461/2022/',
  'translation_draft': True},
 {'code': 'I2',
  'category': 'insects',
  'name_en': 'Butterflies present',
  'name_sn': 'Shavishavi dziripo',
  'meaning_en': 'Presence of butterflies',
  'meaning_sn': 'Shavishavi dziripo',
  'source_citation': 'Bucherie, A., Werner, M., van den Homberg, M. and Tembo, S. (2022) ‘Flash '
                     'flood warnings in context: combining local knowledge and large-scale '
                     'hydro-meteorological patterns’, Natural Hazards and Earth System Sciences, '
                     '22(2), pp. 461–480. Available at: https://doi.org/10.5194/nhess-22-461-2022 '
                     '(Accessed: 10 November 2026).',
  'source_url': 'https://nhess.copernicus.org/articles/22/461/2022/',
  'translation_draft': True},
 {'code': 'I3',
  'category': 'insects',
  'name_en': 'Frogs calling at night',
  'name_sn': 'Matatya achirira usiku',
  'meaning_en': 'Frog calls heard at night',
  'meaning_sn': 'Matatya achirira usiku',
  'source_citation': 'Bucherie, A., Werner, M., van den Homberg, M. and Tembo, S. (2022) ‘Flash '
                     'flood warnings in context: combining local knowledge and large-scale '
                     'hydro-meteorological patterns’, Natural Hazards and Earth System Sciences, '
                     '22(2), pp. 461–480. Available at: https://doi.org/10.5194/nhess-22-461-2022 '
                     '(Accessed: 10 November 2026).',
  'source_url': 'https://nhess.copernicus.org/articles/22/461/2022/',
  'translation_draft': True},
 {'code': 'P1',
  'category': 'plants',
  'name_en': 'Lots of hwakwa fruit',
  'name_sn': 'Hwakwa yakawanda',
  'meaning_en': 'Unusually abundant Hwakwa fruit',
  'meaning_sn': 'Hwakwa yakawanda',
  'source_citation': 'Chanza, N. (2014) Indigenous knowledge and climate change: insights from '
                     'Muzarabani, Zimbabwe. PhD thesis. Nelson Mandela Metropolitan University. '
                     'Available at: https://hdl.handle.net/10948/2004305 (Accessed: 10 November '
                     '2026).',
  'source_url': 'https://hdl.handle.net/10948/2004305',
  'translation_draft': True},
 {'code': 'P2',
  'category': 'plants',
  'name_en': 'Plants turning deep green',
  'name_sn': 'Miti yasvibira zvakanyanya',
  'meaning_en': 'Vegetation turning deep green',
  'meaning_sn': 'Miti yasvibira zvakanyanya',
  'source_citation': 'Bucherie, A., Werner, M., van den Homberg, M. and Tembo, S. (2022) ‘Flash '
                     'flood warnings in context: combining local knowledge and large-scale '
                     'hydro-meteorological patterns’, Natural Hazards and Earth System Sciences, '
                     '22(2), pp. 461–480. Available at: https://doi.org/10.5194/nhess-22-461-2022 '
                     '(Accessed: 10 November 2026).',
  'source_url': 'https://nhess.copernicus.org/articles/22/461/2022/',
  'translation_draft': True},
 {'code': 'P3',
  'category': 'plants',
  'name_en': 'Tamarind full of flowers',
  'name_sn': 'Tamarind ine maruva mazhinji',
  'meaning_en': 'Tamarind trees producing unusually many flowers',
  'meaning_sn': 'Tamarind ine maruva mazhinji',
  'source_citation': 'Šakić Trogrlić, R., Wright, G.B., Duncan, M.J., van den Homberg, M.J.C., '
                     'Adeloye, A.J., Mwale, F.D. and Mwafulirwa, J. (2019) ‘Characterising local '
                     'knowledge across the flood risk management cycle: A case study of Southern '
                     'Malawi’, Sustainability, 11(6), 1681. Available at: '
                     'https://doi.org/10.3390/su11061681 (Accessed: 10 November 2026).',
  'source_url': 'https://www.mdpi.com/2071-1050/11/6/1681',
  'translation_draft': True},
 {'code': 'P4',
  'category': 'plants',
  'name_en': 'Many mangoes',
  'name_sn': 'Mango dzakawanda',
  'meaning_en': 'Increased mango fruit production',
  'meaning_sn': 'Mango dzakawanda',
  'source_citation': 'Šakić Trogrlić, R., Wright, G.B., Duncan, M.J., van den Homberg, M.J.C., '
                     'Adeloye, A.J., Mwale, F.D. and Mwafulirwa, J. (2019) ‘Characterising local '
                     'knowledge across the flood risk management cycle: A case study of Southern '
                     'Malawi’, Sustainability, 11(6), 1681. Available at: '
                     'https://doi.org/10.3390/su11061681 (Accessed: 10 November 2026).',
  'source_url': 'https://www.mdpi.com/2071-1050/11/6/1681',
  'translation_draft': True},
 {'code': 'P5',
  'category': 'plants',
  'name_en': 'Much bamboo by the river',
  'name_sn': 'Mushenjere wakawanda parwizi',
  'meaning_en': 'Plentiful bamboo growing beside riverbanks',
  'meaning_sn': 'Mushenjere wakawanda parwizi',
  'source_citation': 'Šakić Trogrlić, R., Wright, G.B., Duncan, M.J., van den Homberg, M.J.C., '
                     'Adeloye, A.J., Mwale, F.D. and Mwafulirwa, J. (2019) ‘Characterising local '
                     'knowledge across the flood risk management cycle: A case study of Southern '
                     'Malawi’, Sustainability, 11(6), 1681. Available at: '
                     'https://doi.org/10.3390/su11061681 (Accessed: 10 November 2026).',
  'source_url': 'https://www.mdpi.com/2071-1050/11/6/1681',
  'translation_draft': True},
 {'code': 'S1',
  'category': 'sky',
  'name_en': 'East wind before a storm',
  'name_sn': 'Mhepo yekumabvazuva isati yanaya',
  'meaning_en': 'Easterly winds preceding a storm',
  'meaning_sn': 'Mhepo yekumabvazuva isati yanaya',
  'source_citation': 'Ncube-Phiri, S., Mudavanhu, C. and Mucherera, B. (2014) ‘The complexity of '
                     'maladaptation strategies to disasters: The case of Muzarabani, Zimbabwe’, '
                     'Jàmbá: Journal of Disaster Risk Studies, 6(1), a145. Available at: '
                     'https://doi.org/10.4102/jamba.v6i1.145 (Accessed: 10 November 2026).',
  'source_url': 'https://doi.org/10.4102/jamba.v6i1.145',
  'translation_draft': True},
 {'code': 'S2',
  'category': 'sky',
  'name_en': 'Heavy rain over 4 hours',
  'name_sn': 'Mvura yakanyanya kupfuura maawa mana',
  'meaning_en': 'Torrential rainfall continuing for more than four hours',
  'meaning_sn': 'Mvura yakanyanya kupfuura maawa mana',
  'source_citation': 'Ncube-Phiri, S., Mudavanhu, C. and Mucherera, B. (2014) ‘The complexity of '
                     'maladaptation strategies to disasters: The case of Muzarabani, Zimbabwe’, '
                     'Jàmbá: Journal of Disaster Risk Studies, 6(1), a145. Available at: '
                     'https://doi.org/10.4102/jamba.v6i1.145 (Accessed: 10 November 2026).',
  'source_url': 'https://doi.org/10.4102/jamba.v6i1.145',
  'translation_draft': True},
 {'code': 'S3',
  'category': 'sky',
  'name_en': 'Dark rain clouds',
  'name_sn': 'Makore matema emvura',
  'meaning_en': 'Dark rain clouds',
  'meaning_sn': 'Makore matema emvura',
  'source_citation': 'Dube, E. and Munsaka, E. (2018) ‘The contribution of indigenous knowledge to '
                     'disaster risk reduction activities in Zimbabwe: A big call to '
                     'practitioners’, Jàmbá: Journal of Disaster Risk Studies, 10(1), a493. '
                     'Available at: https://doi.org/10.4102/jamba.v10i1.493 (Accessed: 10 November '
                     '2026).',
  'source_url': 'https://doi.org/10.4102/jamba.v10i1.493',
  'translation_draft': True},
 {'code': 'S4',
  'category': 'sky',
  'name_en': 'Wind blowing towards the west',
  'name_sn': 'Mhepo ichienda kumadokero',
  'meaning_en': 'Westward wind',
  'meaning_sn': 'Mhepo ichienda kumadokero',
  'source_citation': 'Motsumi, M.M. and Nemakonde, L.D. (2025) ‘Indigenous early warning '
                     'indicators for improving natural hazard predictions’, Jàmbá: Journal of '
                     'Disaster Risk Studies, 17(1), a1754. Available at: '
                     'https://doi.org/10.4102/jamba.v17i1.1754 (Accessed: 10 November 2026).',
  'source_url': 'https://doi.org/10.4102/jamba.v17i1.1754',
  'translation_draft': True},
 {'code': 'S5',
  'category': 'sky',
  'name_en': 'Ring around the moon',
  'name_sn': 'Mwedzi une denderedzwa',
  'meaning_en': 'A halo around the moon',
  'meaning_sn': 'Mwedzi une denderedzwa',
  'source_citation': 'Šakić Trogrlić, R., Wright, G.B., Duncan, M.J., van den Homberg, M.J.C., '
                     'Adeloye, A.J., Mwale, F.D. and Mwafulirwa, J. (2019) ‘Characterising local '
                     'knowledge across the flood risk management cycle: A case study of Southern '
                     'Malawi’, Sustainability, 11(6), 1681. Available at: '
                     'https://doi.org/10.3390/su11061681 (Accessed: 10 November 2026).',
  'source_url': 'https://www.mdpi.com/2071-1050/11/6/1681',
  'translation_draft': True},
 {'code': 'R1',
  'category': 'river',
  'name_en': 'River above tree marks',
  'name_sn': 'Rwizi rwapfuura mavara pamiti',
  'meaning_en': 'Rising river water compared with markings on riverside trees',
  'meaning_sn': 'Rwizi rwapfuura mavara pamiti',
  'source_citation': 'Ncube-Phiri, S., Mudavanhu, C. and Mucherera, B. (2014) ‘The complexity of '
                     'maladaptation strategies to disasters: The case of Muzarabani, Zimbabwe’, '
                     'Jàmbá: Journal of Disaster Risk Studies, 6(1), a145. Available at: '
                     'https://doi.org/10.4102/jamba.v6i1.145 (Accessed: 10 November 2026).',
  'source_url': 'https://doi.org/10.4102/jamba.v6i1.145',
  'translation_draft': True},
 {'code': 'R2',
  'category': 'river',
  'name_en': 'River roaring louder',
  'name_sn': 'Rwizi rwuchitinhira zvikuru',
  'meaning_en': 'Increasing sound / roar of river water',
  'meaning_sn': 'Rwizi rwuchitinhira zvikuru',
  'source_citation': 'Šakić Trogrlić, R., Wright, G.B., Duncan, M.J., van den Homberg, M.J.C., '
                     'Adeloye, A.J., Mwale, F.D. and Mwafulirwa, J. (2019) ‘Characterising local '
                     'knowledge across the flood risk management cycle: A case study of Southern '
                     'Malawi’, Sustainability, 11(6), 1681. Available at: '
                     'https://doi.org/10.3390/su11061681 (Accessed: 10 November 2026).',
  'source_url': 'https://www.mdpi.com/2071-1050/11/6/1681',
  'translation_draft': True}]
LEGACY = ('river_muddy','frogs_calling','ants_moving','hippos_leaving','continuous_rain','birds_leaving')

def seed(apps, schema_editor):
    Indicator = apps.get_model('iks', 'Indicator')
    Report = apps.get_model('iks', 'IksReport')
    alias = schema_editor.connection.alias
    Indicator.objects.using(alias).filter(code__in=LEGACY).update(active=False)
    for row in ROWS:
        values = dict(row)
        code = values.pop('code')
        Indicator.objects.using(alias).update_or_create(code=code, defaults={**values, 'active':True})
    # Do not reinterpret an old dummy observation as a new literature sign.
    for indicator in Indicator.objects.using(alias).all():
        Report.objects.using(alias).filter(indicator_id=indicator.pk, group='').update(group=indicator.category)


class Migration(migrations.Migration):
    dependencies = [('iks','0010_menureceipt_iksreport_group_iksreport_language_and_more')]
    operations = [migrations.RunPython(seed, migrations.RunPython.noop)]
