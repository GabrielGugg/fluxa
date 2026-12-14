"""Undo/redo commands."""
from PySide6.QtGui import QUndoCommand

from .items import ConnectorItem


def _order(items, connectors_last=True):
    shapes = [i for i in items if not isinstance(i, ConnectorItem)]
    conns = [i for i in items if isinstance(i, ConnectorItem)]
    return shapes + conns if connectors_last else conns + shapes


class AddCommand(QUndoCommand):
    def __init__(self, scene, items, text="Adicionar"):
        super().__init__(text)
        self.scene = scene
        self.items = list(items)

    def redo(self):
        for it in _order(self.items):
            self.scene.add_item(it)
        self.scene.after_change()

    def undo(self):
        for it in _order(self.items, False):
            self.scene.remove_item(it)
        self.scene.after_change()


class RemoveCommand(QUndoCommand):
    def __init__(self, scene, items, text="Excluir"):
        super().__init__(text)
        self.scene = scene
        items = list(items)
        extra = []
        for it in items:
            for c in list(getattr(it, "connectors", ())):
                if c not in items and c not in extra:
                    extra.append(c)
        self.items = items + extra
        # connector states to restore attachments on undo
        self.states = {c: c.get_state() for c in self.items if isinstance(c, ConnectorItem)}

    def redo(self):
        for it in _order(self.items, False):
            self.scene.remove_item(it)
        self.scene.after_change()

    def undo(self):
        for it in _order(self.items):
            self.scene.add_item(it)
        for c, st in self.states.items():
            c.set_state(st)
        self.scene.after_change()


class StateCommand(QUndoCommand):
    MERGE_ID = 4711

    def __init__(self, scene, items, before, after, text="Alterar", merge_key=None):
        super().__init__(text)
        self.scene = scene
        self.items = list(items)
        self.before = list(before)
        self.after = list(after)
        self.merge_key = merge_key

    def _apply(self, states):
        pairs = list(zip(self.items, states))
        pairs.sort(key=lambda p: isinstance(p[0], ConnectorItem))
        for it, st in pairs:
            if it.scene() is self.scene:
                it.set_state(st)
        self.scene.after_change()

    def redo(self):
        self._apply(self.after)

    def undo(self):
        self._apply(self.before)

    def id(self):
        return self.MERGE_ID if self.merge_key else -1

    def mergeWith(self, other):
        if not isinstance(other, StateCommand) or other.merge_key != self.merge_key or other.items != self.items:
            return False
        self.after = other.after
        return True
