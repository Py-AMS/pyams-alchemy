#
# Copyright (c) 2015-2021 Thierry Florac <tflorac AT ulthar.net>
# All Rights Reserved.
#
# This software is subject to the provisions of the Zope Public License,
# Version 2.1 (ZPL).  A copy of the ZPL should accompany this distribution.
# THIS SOFTWARE IS PROVIDED "AS IS" AND ANY AND ALL EXPRESS OR IMPLIED
# WARRANTIES ARE DISCLAIMED, INCLUDING, BUT NOT LIMITED TO, THE IMPLIED
# WARRANTIES OF TITLE, MERCHANTABILITY, AGAINST INFRINGEMENT, AND FITNESS
# FOR A PARTICULAR PURPOSE.
#

"""PyAMS_alchemy.zmi.test module

This module defines SQLAlchemy engines test components.
"""

from html import escape

from itertools import tee
from sqlalchemy.exc import DatabaseError, ResourceClosedError
from sqlalchemy.sql import text
from zope.interface import Interface, alsoProvides
from zope.schema import Text

from myams_js.interfaces import IContentUIConfiguration, ITableColumnUIConfiguration, IUIConfiguration
from pyams_alchemy.engine import get_user_session
from pyams_alchemy.interfaces import IAlchemyEngineUtility, MANAGE_SQL_ENGINES_PERMISSION
from pyams_alchemy.zmi.interfaces import IAlchemyEngineTesttable, IAlchemyManagerEnginesTable
from pyams_form.ajax import ajax_form_config
from pyams_form.button import Buttons, handler
from pyams_form.field import Fields
from pyams_form.interfaces.form import IAJAXFormRenderer, IGroup
from pyams_layer.interfaces import IPyAMSLayer
from pyams_skin.schema.button import CloseButton, SubmitButton
from pyams_skin.viewlet.help import AlertMessage
from pyams_skin.viewlet.menu import MenuItem
from pyams_table.column import GetAttrColumn
from pyams_table.interfaces import IValues
from pyams_utils.adapter import ContextRequestViewAdapter, adapter_config
from pyams_utils.dict import camel_dict, merge_dict
from pyams_utils.factory import create_object, factory_config
from pyams_utils.interfaces.data import IObjectData
from pyams_utils.list import boolean_iter
from pyams_utils.url import absolute_url
from pyams_viewlet.viewlet import viewlet_config
from pyams_zmi.form import AdminModalAddForm, FormGroupSwitcher
from pyams_zmi.interfaces import IAdminLayer
from pyams_zmi.interfaces.table import ITableActionsColumnMenu
from pyams_zmi.table import Table
from pyams_zmi.ui.form import AdminEditFormUIConfiguration
from pyams_zmi.ui.table import ColumnContentUIConfiguration, TableContentUIConfiguration

__docformat__ = 'restructuredtext'

from pyams_alchemy import _  # pylint: disable=ungrouped-imports


@viewlet_config(name='test',
                context=IAlchemyEngineUtility, request=IAdminLayer, view=IAlchemyManagerEnginesTable,
                manager=ITableActionsColumnMenu, weight=10)
class AlchemyManagerTestColumn(MenuItem):
    """SQLAlchemy manager name column"""

    label = _("Test engine")

    permission = MANAGE_SQL_ENGINES_PERMISSION
    href = 'test-sql-engine.html'
    modal_target = True

    def get_href(self):
        return absolute_url(self.context, self.request, self.href)


class IAlchemyEngineTestQuery(Interface):
    """SQLAlchemy engine test interface"""

    query = Text(title=_("SQL query"),
                 description=_("Enter valid SQL code; WARNING: query will NOT be committed!!"),
                 required=True)


class IAlchemyEngineTestButtons(Interface):
    """SQLAlchemy engine test buttons"""

    test = SubmitButton(name='test',
                        title=_("Execute query"))

    close = CloseButton(name='close',
                        title=_("Close"))


@ajax_form_config(name='test-sql-engine.html',
                  context=IAlchemyEngineUtility, layer=IPyAMSLayer,
                  permission=MANAGE_SQL_ENGINES_PERMISSION)
class AlchemyEngineTestForm(AdminModalAddForm):
    # pylint: disable=abstract-method
    """SQLAlchemy engine test form"""

    subtitle = _("SQL test")
    modal_class = 'modal-max'

    fields = Fields(Interface)
    buttons = Buttons(IAlchemyEngineTestButtons)

    @handler(IAlchemyEngineTestButtons['test'])
    def handle_test(self, action):
        """Query test button handler"""
        data, errors = self.extract_data()
        if not errors:
            self.finished_state.update({
                'action': action,
                'changes': data
            })


@adapter_config(required=(AlchemyEngineTestForm, IAdminLayer),
                provides=IUIConfiguration)
class AlchemyEngineTestFormUIConfiguration(AdminEditFormUIConfiguration):
    """SQLAlchemy engine query group UI configuration"""

    def to_ui_config(self, **kwargs):
        result = super().to_ui_config(**kwargs)
        result['content'][0]['props']['config']['content'].append({
            'component': 'ui.content-container',
            'props': {
                'id': 'sql-test-target',
                'class_name': 'px-0'
            }
        })
        return result


@adapter_config(name='query',
                required=(IAlchemyEngineUtility, IAdminLayer, AlchemyEngineTestForm),
                provides=IGroup)
class AlchemyEngineQueryGroup(FormGroupSwitcher):
    """SQLAlchemy engine query group"""

    legend = _("Test SQLAlchemy engine")
    fields = Fields(IAlchemyEngineTestQuery)
    switcher_mode = 'always'

    def update_widgets(self, prefix=None, use_form_mode=True):
        super().update_widgets(prefix, use_form_mode)
        query = self.widgets.get('query')
        if query is not None:
            query.add_class('height-100')
            query.widget_css_class = "editor height-100px"
            query.object_data = {
                'ams-filename': 'query.sql'
            }
            alsoProvides(query, IObjectData)


@adapter_config(name='test',
                required=(IAlchemyEngineUtility, IAdminLayer, AlchemyEngineTestForm),
                provides=IAJAXFormRenderer)
class AlchemyEngineTestActionRenderer(ContextRequestViewAdapter):
    """SQLAlchemy engine test action renderer"""

    def render(self, changes):
        """AJAX form renderer"""
        if not changes:
            return None
        request = self.request
        table = create_object(IAlchemyEngineTesttable, context=self.context, request=request, form=self.view)
        table_config = request.registry.queryMultiAdapter((table, request), IContentUIConfiguration)
        if table_config is not None:
            try:
                table.update()
            except DatabaseError as exc:
                return {
                    'status': 'error',
                    '@myams.message': str(exc).split('\n')
                }
            else:
                content = []
                if len(table.rows) >= table.batch_size:
                    alert = AlertMessage(self.context, self.request, self, None)
                    alert._message = self.request.localizer.translate(
                            _("Request results contains more than {batch} records; only the "
                              "first records are displayed.")).format(batch=table.batch_size)
                    alert.status = 'warning'
                    alert_config = request.registry.queryMultiAdapter((alert, request), IContentUIConfiguration)
                    if alert_config is not None:
                        content.append(alert_config.to_ui_config())
                content.append(table_config.to_ui_config())
                return camel_dict({
                    'status': 'success',
                    'keep_modal_open': True,
                    '@myams.events': [
                        {
                            'type': 'content:reload',
                            'payload': {
                                'target_id': 'sql-test-target',
                                'content': [{
                                    'component': 'ui.card',
                                    'props': {
                                        'title': self.request.localizer.translate(_("SQL query results")),
                                        'class_name': 'fieldset-card px-3',
                                        'items': content
                                    }
                                }]
                            }
                        }
                    ]
                })


class SQLColumn(GetAttrColumn):
    """SQL column"""

    default_value = '--'

    def __init__(self, context, request, table, col):
        super().__init__(context, request, table)
        self.__name__ = col
        self.header = col
        self.attr_name = col

    def get_value(self, obj):
        if obj is not None and self.attr_name is not None:
            value = getattr(obj, self.attr_name)
            if value is None:
                return escape('<NULL>')
            return escape(str(value))
        return self.default_value


@adapter_config(required=(SQLColumn, IAdminLayer),
                provides=ITableColumnUIConfiguration)
class SQLColumnUIConfiguration(ColumnContentUIConfiguration):
    """SQL column UI configuration"""

    def get_column_config(self, **kwargs):
        """Column configuration getter"""
        column = self.context
        yield {
            'data': column.header,
            'title': column.header
        }

    def get_cell_content(self, item, colspan):
        """Cell content getter"""
        column = self.context
        return {
            column.header: self.context.get_value(item)
        }


@factory_config(IAlchemyEngineTesttable)
class AlchemyEngineTestTable(Table):
    """SQLAlchemy engine test table"""

    def __init__(self, context, request, form):
        super().__init__(context, request)
        self.form = form
        self.results = ()

    batch_size = 999
    sort_on = None

    css_classes = {
        'table': 'table-striped table-hover table-xs'
    }

    @property
    def object_data(self):
        """Table data getter"""
        result = super().object_data.copy()
        result.update({
            'col-reorder': True,
            'buttons': 'all',
            'order': []
        })
        return result

    def update(self):
        data = self.form.finished_state.get('changes')  # pylint: disable=no-member
        if 'query' in data:
            session = get_user_session(self.context.name, join=False, twophase=False,
                                       use_zope_extension=False)
            try:
                self.results = list(session.execute(text(data['query'])))
            except ResourceClosedError:
                pass
        super().update()

    def init_columns(self):
        columns = []
        has_values, values = boolean_iter(self.values)
        if has_values:
            rows, _values = tee(values)
            try:
                row = next(rows)
            except StopIteration:
                pass
            else:
                for col in row._mapping.keys():
                    column = SQLColumn(self.context, self.request, self, col)
                    columns.append(column)
        self.columns = columns

    def render(self):
        result = super().render()
        if len(self.rows) == self.batch_size:
            alert = AlertMessage(self.context, self.request, self, None)
            alert.status = 'warning'
            alert.css_class = 'p-1 mb-0'
            # pylint: disable=protected-access
            alert._message = self.request.localizer.translate(
                _("Request results contains more than {batch} records; only the "
                  "first records are displayed.")).format(batch=self.batch_size)
            alert.update()
            result += alert.render()
        return result


@adapter_config(required=(IAlchemyEngineUtility, IAdminLayer, IAlchemyEngineTesttable),
                provides=IValues)
class AlchemyEngineTestTableValues(ContextRequestViewAdapter):
    """SQLAlchemy engine test table values"""

    @property
    def values(self):
        """Alchemy engine test table values getter"""
        yield from self.view.results


@adapter_config(required=(IAlchemyEngineTesttable, IAdminLayer),
                provides=IContentUIConfiguration)
class AlchemyEngineTestTableUIConfiguration(TableContentUIConfiguration):
    """SQLAlchemy engine test table UI configuration"""

    def to_ui_config(self, **kwargs):
        """Table UI configuration getter"""
        return merge_dict({
            'props': {
                'buttons': [
                    'copy', 'csv', 'excel', 'pdf', 'print'
                ]
            }
        }, super().to_ui_config(**kwargs))
