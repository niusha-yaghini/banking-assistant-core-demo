"""Backend-owned, versioned informational component registry.

Only already rendered authorized values enter these constructors. No callbacks,
HTML, arbitrary URLs or model-supplied chart numbers are accepted.
"""
from decimal import Decimal, InvalidOperation
from types import MappingProxyType
from ..contracts import (ChartBlock, ChartPoint, CollectionBlock, DividerBlock,
                         MetricBlock, ProgressBlock, TextBlock)
from app.v3.application.ports.llm import ProviderError

COMPONENT_VERSION = 1
COMPONENTS = MappingProxyType({
    'text': TextBlock, 'heading': TextBlock, 'summary': TextBlock,
    'metric': MetricBlock, 'table': CollectionBlock, 'list': CollectionBlock,
    'key_value': CollectionBlock, 'collapsible': CollectionBlock,
    'chart': ChartBlock, 'progress': ProgressBlock, 'divider': DividerBlock,
})


def block(kind, **values):
    return COMPONENTS[kind](type=kind, **values)


def chart(kind, headers, cells, numbers):
    if len(headers) != 2 or not cells or len(cells) != len(numbers):
        raise ProviderError('INVALID_RESPONSE_BINDING')
    points = []
    for (label, value), raw in zip(cells, numbers):
        # No bool, float, null or user-provided numeric payloads. The caller
        # has already checked field semantics against the typed catalog.
        if type(raw) not in (int, str):
            raise ProviderError('INVALID_RESPONSE_BINDING')
        points.append(ChartPoint(label=label, value=value, number=str(raw)))
    return block('chart', chart_type=kind, x_label=headers[0], y_label=headers[1], points=tuple(points))


def progress(label, value, raw):
    # Only an explicitly bound ratio is eligible, never a bank balance or an
    # inferred denominator. The exact value remains visible beside the bar.
    try:
        ratio = Decimal(raw)
        if not ratio.is_finite() or not 0 <= ratio <= 1:
            raise ValueError('out of range')
        return block('progress', label=label, value=value, basis_points=int(ratio * 10000))
    except (InvalidOperation, TypeError, ValueError):
        raise ProviderError('INVALID_RESPONSE_BINDING') from None
