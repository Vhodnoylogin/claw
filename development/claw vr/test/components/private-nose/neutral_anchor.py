"""Require complete same-command neutral acknowledgement before publishing calibration."""

from copy import deepcopy

from private_right_driver import public_frame


def wait_owned_neutral(session, deadline):
    from skyrim_autotest.vr_control import Control

    frame = session.state['hardwareFrame']
    original = deepcopy(frame['_publication'])
    base = public_frame(frame)
    owner = session.state['hardwareOwner']
    if original['owner'] != owner or any(
            base[side]['controller']['pressed'] or base[side]['controller']['touched'] or
            base[side]['controller']['axes'] != [[0., 0.]] * 5 for side in ('left', 'right')):
        raise ValueError('Calibration requires the original owned neutral input')

    control = Control(session, deadline=deadline)
    proof = control.observe_neutral(owner, original['command'])
    accepted = proof['acknowledgedPublication']
    live = session.state['hardwareFrame']
    newest = live['_publication']
    original_order = (original['sequence'], original['publishedTickMs'])
    accepted_order = (accepted['sequence'], accepted['publishedTickMs'])
    newest_order = (newest['sequence'], newest['publishedTickMs'])
    if (public_frame(live) != base or session.state['hardwareOwner'] != owner or
            newest['owner'] != owner or newest['command'] != original['command'] or
            not original_order <= accepted_order <= newest_order or
            not original['publishedTickMs'] <= accepted['publishedTickMs'] <= newest['publishedTickMs']):
        raise ValueError('Acknowledged neutral publication changed the attached calibration input')
    return base, accepted, proof['driverReceipt']['driverInstance']
