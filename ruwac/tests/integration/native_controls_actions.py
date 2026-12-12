"""Activate the real GTK Controls widgets through the owned Mutter seat."""
import time

from gi.repository import GLib
from spike import eventually


def click_widget(command, notify, widget):
    window = command('gui', 'chrome')
    previous = None
    last_change = time.monotonic()

    def settled_bounds():
        nonlocal previous, last_change
        bounds = command('gui', 'chrome', widget_bounds=widget)['bounds']
        now = time.monotonic()
        if bounds is None or bounds != previous:
            previous = bounds
            last_change = now
            return None
        if now - last_change < .25:
            return None
        x, y, width, height = bounds
        if (width > 0 and height > 0 and 0 <= x and 0 <= y
                and x + width <= window['window_width'] and y + height <= window['window_height']):
            return bounds
        return None

    x, y, width, height = eventually(settled_bounds)
    notify('NotifyPointerMotionRelative', GLib.Variant('(dd)', (-10000., -10000.)))
    time.sleep(.03)
    # Short steps align the virtual pointer with the measured GTK bounds.
    for _ in range(20):
        notify('NotifyPointerMotionRelative', GLib.Variant('(dd)', ((x + width/2)/20, (y + height/2)/20)))
        time.sleep(.015)
    time.sleep(.08)
    notify('NotifyPointerButton', GLib.Variant('(ib)', (272, True)))
    time.sleep(.08)
    notify('NotifyPointerButton', GLib.Variant('(ib)', (272, False)))


def controls_click(command, notify, name):
    if not command('gui', 'chrome')['maximized']:
        command('gui', 'chrome', maximized=True)
        eventually(lambda: command('gui', 'chrome')['maximized'])
    click_widget(command, notify, 'controls-button')
    eventually(lambda: command('gui', 'chrome')['open'])
    click_widget(command, notify, name)
    eventually(lambda: not command('gui', 'chrome')['open'])
