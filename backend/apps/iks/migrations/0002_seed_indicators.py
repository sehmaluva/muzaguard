from django.db import migrations

# Frozen original seed. Never import the evolving runtime registry here.
INDICATORS = [{'code': 'river_muddy',
  'name_en': 'River turning muddy and rising',
  'name_sn': 'Rwizi rwuri kusviba uye kukwira',
  'category': 'weather',
  'meaning_en': 'The river changes colour and begins to cover its banks.',
  'meaning_sn': 'Rwizi rwunoshanduka ruvara uye rwutanga kufukidza magombe.',
  'season': 'Rainy season'},
 {'code': 'frogs_calling',
  'name_en': 'Unusual frog calls',
  'name_sn': 'Matatya achichema zvisina mwero',
  'category': 'animals',
  'meaning_en': 'Frogs call more than usual, which residents read as coming heavy rain.',
  'meaning_sn': 'Matatya anochema zvakanyanya, chiratidzo chemvura inouya.',
  'season': 'Rainy season'},
 {'code': 'ants_moving',
  'name_en': 'Ants moving to higher ground',
  'name_sn': 'Masvosve achikwira nzvimbo yakakwirira',
  'category': 'insects',
  'meaning_en': 'Ants leave low ground before water arrives.',
  'meaning_sn': 'Masvosve anosiya nzvimbo yakaderera mvura isati yasvika.',
  'season': 'Rainy season'},
 {'code': 'hippos_leaving',
  'name_en': 'Hippos leaving the channel',
  'name_sn': 'Mvuu dzabuda murwizi',
  'category': 'animals',
  'meaning_en': 'Hippos move out of the channel when the river is about to rise sharply.',
  'meaning_sn': 'Mvuu dzinobuda murwizi kana rwuri kuda kukwira zvakanyanya.',
  'season': 'Rainy season'},
 {'code': 'continuous_rain',
  'name_en': 'Rain that does not stop',
  'name_sn': 'Mvura isingaregi kunaya',
  'category': 'weather',
  'meaning_en': 'Rain continues long enough that the ground and river can no longer take it.',
  'meaning_sn': 'Mvura inonaya kwenguva refu, ivhu nerwizi zvisisagone kuitora.',
  'season': 'Rainy season'},
 {'code': 'birds_leaving',
  'name_en': 'Birds leaving nests by the river',
  'name_sn': 'Shiri dzasiya matendere ari pedyo nerwizi',
  'category': 'animals',
  'meaning_en': 'Birds abandon nests close to the river ahead of rising water.',
  'meaning_sn': 'Shiri dzinosiya matendere ari pedyo nerwizi mvura isati yakwira.',
  'season': 'Rainy season'}]


def seed_indicators(apps, schema_editor):
    Indicator = apps.get_model("iks", "Indicator")
    for item in INDICATORS:
        data = dict(item)
        code = data.pop("code")
        Indicator.objects.using(schema_editor.connection.alias).update_or_create(code=code, defaults=data)


class Migration(migrations.Migration):
    dependencies = [("iks", "0001_initial")]
    operations = [migrations.RunPython(seed_indicators, migrations.RunPython.noop)]
