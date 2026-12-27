"""CLAW actor policy, solver checks and native morph dispatch for the private test kit."""
PLUGIN = {'id': 'claw', 'modules': ['preset_domain', 'morph_session', 'morph_analysis', 'morph_qualification',
                                   'matrix_evaluator', 'matrix_lifecycle', 'human_provider_config', 'manual_scene']}

from . import preset_domain, morph_session, matrix_lifecycle
from .interactive_bindings import BindingError

SELECTORS = {'quantity': (preset_domain,)}
NATIVE_KEYS = {'morphSession', 'matrixLifecycle'}
domain = morph_session


def native_policy(settings, bindings, error):
    if 'matrixLifecycle' in settings:
        if 'morphSession' in settings or settings.get('npcPersistence') is not True:
            raise error('matrixLifecycle requires NPC persistence and a separate policy from morphSession')
        return {'matrixLifecycle': matrix_lifecycle.validate_config(settings['matrixLifecycle'], bindings)}
    return {'morphSession': morph_session.validate_config(settings['morphSession'], bindings)}


def roster_size(settings, edition):
    policy = settings.get('matrixLifecycle')
    if policy is None:
        return 6
    if (edition != 'se' or type(policy) is not dict or type(policy.get('maximumFixtures')) is not int
            or policy['maximumFixtures'] != 2):
        raise BindingError('Two-actor persistence requires the explicit SE matrixLifecycle policy')
    return 2


def allow_freeze(settings, edition):
    matrix = settings.get('matrixLifecycle')
    return bool(settings.get('morphSession') or
                (edition == 'se' and type(matrix) is dict and matrix.get('freezeActors') is True))
