"""Lektier som huskeliste."""

from __future__ import annotations

from homeassistant.components.todo import (
    TodoItem,
    TodoItemStatus,
    TodoListEntity,
    TodoListEntityFeature,
)
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .coordinator import SkoleintraCoordinator, SkoleintraEntry
from .entity import SkoleintraEntity
from .models import Child


async def async_setup_entry(
    hass: HomeAssistant,
    entry: SkoleintraEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Opret én liste pr. barn."""
    coordinator = entry.runtime_data
    async_add_entities(
        HomeworkList(coordinator, child) for child in coordinator.children
    )


class HomeworkList(SkoleintraEntity, TodoListEntity):
    """Lektier for ét barn. Kan krydses af, men ikke ændres."""

    _attr_name = "Lektier"
    _attr_icon = "mdi:book-open-variant"
    # Redigeringsvinduet sender altid frist og tekst med, også når de er uændrede.
    _attr_supported_features = (
        TodoListEntityFeature.UPDATE_TODO_ITEM
        | TodoListEntityFeature.SET_DUE_DATE_ON_ITEM
        | TodoListEntityFeature.SET_DESCRIPTION_ON_ITEM
    )

    def __init__(self, coordinator: SkoleintraCoordinator, child: Child) -> None:
        """Opret listen."""
        super().__init__(coordinator, "todo", "lektier", child)
        self._child = child

    @property
    def todo_items(self) -> list[TodoItem]:
        """Lektierne."""
        items = []
        for homework in self.coordinator.data.homework.get(self._child.id, []):
            first, *rest = homework.text.splitlines()
            summary = f"{homework.subject}: {first}"
            short = len(summary) <= 120 and not rest
            items.append(
                TodoItem(
                    uid=homework.uid,
                    summary=summary if len(summary) <= 120 else f"{summary[:117]}...",
                    description=None if short else homework.text,
                    due=homework.due,
                    status=(
                        TodoItemStatus.COMPLETED
                        if self.coordinator.is_done(homework.uid)
                        else TodoItemStatus.NEEDS_ACTION
                    ),
                )
            )
        return items

    async def async_update_todo_item(self, item: TodoItem) -> None:
        """Kryds af, eller fortryd. Gemmes kun i Home Assistant."""
        known = {existing.uid: existing for existing in self.todo_items}
        if item.uid is None or (current := known.get(item.uid)) is None:
            raise ServiceValidationError("Lektien findes ikke længere")
        if (
            item.summary != current.summary
            or item.due != current.due
            or (item.description or "").strip() != (current.description or "").strip()
        ):
            raise ServiceValidationError("Lektier kan krydses af, men ikke omskrives")
        self.coordinator.set_done(item.uid, item.status == TodoItemStatus.COMPLETED)
