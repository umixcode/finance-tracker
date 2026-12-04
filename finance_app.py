"""Personal Finance Tracker - desktop UI (PySide6) on top of the PostgreSQL schema.

Run with:
    .venv/bin/python finance_app.py
"""

import calendar
import csv
import os
import sys
from datetime import date, datetime

import psycopg
from PySide6.QtCharts import (
    QBarCategoryAxis,
    QBarSeries,
    QBarSet,
    QChart,
    QChartView,
    QDateTimeAxis,
    QHorizontalBarSeries,
    QLineSeries,
    QValueAxis,
)
from PySide6.QtCore import QDate, QDateTime, QMargins, Qt, QTime
from PySide6.QtGui import QColor, QCursor, QFont, QPainter, QPen
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QComboBox,
    QDateEdit,
    QDateTimeEdit,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QToolTip,
    QVBoxLayout,
    QWidget,
)


MONTH_NAMES = list(calendar.month_name)[1:]

GREEN = "#2e9e5b"
ORANGE = "#e08a1e"
RED = "#d64545"
BLUE = "#3b82c4"


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def money(value):
    value = float(value or 0)
    return f"-${-value:,.2f}" if value < 0 else f"${value:,.2f}"


def spending_end(end):
    """Spending only counts transactions up to now, so future-dated ones are excluded."""
    return min(datetime(end.year, end.month, end.day), datetime.now())


def month_bounds(year, month):
    start = date(year, month, 1)
    end = date(year + 1, 1, 1) if month == 12 else date(year, month + 1, 1)
    return start, end


def to_msecs(value):
    """Convert a date/datetime into Qt's milliseconds-since-epoch."""
    if not isinstance(value, datetime):
        value = datetime(value.year, value.month, value.day)

    return QDateTime(
        QDate(value.year, value.month, value.day),
        QTime(value.hour, value.minute, value.second)
    ).toMSecsSinceEpoch()


def usage_color(used):
    if used > 1:
        return RED
    if used > 0.8:
        return ORANGE
    return GREEN


def is_dark_mode():
    return QApplication.styleHints().colorScheme() == Qt.ColorScheme.Dark


def show_error(parent, error):
    QMessageBox.critical(parent, "Database error", str(error))


# ---------------------------------------------------------------------------
# Database access
# ---------------------------------------------------------------------------

class Database:
    def __init__(self):
        self.conn = psycopg.connect(
            host="localhost",
            port=5432,
            dbname="finance_tracker",
            user="umar",
            password=os.getenv("PGPASSWORD", ""),
            autocommit=True
        )

    def fetch_all(self, sql, params=None):
        return self.conn.execute(sql, params).fetchall()

    def fetch_one(self, sql, params=None):
        return self.conn.execute(sql, params).fetchone()

    # Users ---------------------------------------------------------------

    def users(self):
        return self.fetch_all("""
            SELECT user_id, username
            FROM users
            ORDER BY user_id;
        """)

    def add_user(self, username):
        # Every user gets an account so they can record transactions
        with self.conn.transaction():
            user_id = self.fetch_one("""
                INSERT INTO users (username)
                VALUES (%s)
                RETURNING user_id;
            """, (username,))[0]

            self.conn.execute("""
                INSERT INTO account (user_id)
                VALUES (%s);
            """, (user_id,))

        return user_id

    # Periods -------------------------------------------------------------

    def periods(self, user_id):
        """Months (year, month) that have a budget or transactions for the user."""
        periods = {(date.today().year, date.today().month)}

        for month, year in self.fetch_all("""
            SELECT DISTINCT month, year
            FROM budget
            WHERE user_id = %s;
        """, (user_id,)):
            month_name = str(month).strip().capitalize()
            if month_name in MONTH_NAMES and year:
                periods.add((int(year), MONTH_NAMES.index(month_name) + 1))

        for year, month in self.fetch_all("""
            SELECT DISTINCT
                EXTRACT(YEAR FROM t.transaction_time)::int,
                EXTRACT(MONTH FROM t.transaction_time)::int
            FROM transactions t
            JOIN account a
                ON t.account_id = a.account_id
            WHERE a.user_id = %s;
        """, (user_id,)):
            periods.add((year, month))

        return sorted(periods, reverse=True)

    # Accounts ------------------------------------------------------------

    def accounts(self, user_id):
        return self.fetch_all("""
            SELECT
                a.account_id,
                a.total_balance,
                COUNT(t.transaction_id) AS transaction_count,
                COALESCE(SUM(t.amount), 0) AS total_spent,
                MAX(t.transaction_time) AS last_transaction
            FROM account a
            LEFT JOIN transactions t
                ON t.account_id = a.account_id
               AND t.transaction_time < CURRENT_TIMESTAMP
            WHERE a.user_id = %s
            GROUP BY a.account_id, a.total_balance
            ORDER BY a.account_id;
        """, (user_id,))

    def add_account(self, user_id, balance):
        return self.fetch_one("""
            INSERT INTO account (user_id, total_balance)
            VALUES (%s, %s)
            RETURNING account_id;
        """, (user_id, balance))[0]

    def update_balance(self, user_id, account_id, balance):
        self.conn.execute("""
            UPDATE account
            SET total_balance = %s
            WHERE account_id = %s
              AND user_id = %s;
        """, (balance, account_id, user_id))

    # Budgets -------------------------------------------------------------

    def budget_for(self, user_id, year, month):
        row = self.fetch_one("""
            SELECT budget_balance
            FROM budget
            WHERE user_id = %s
              AND year = %s
              AND LOWER(TRIM(month)) = LOWER(%s)
            ORDER BY budget_id DESC
            LIMIT 1;
        """, (user_id, year, MONTH_NAMES[month - 1]))

        return float(row[0]) if row and row[0] is not None else 0.0

    def budget_history(self, user_id):
        return self.fetch_all("""
            SELECT
                b.budget_id,
                b.month,
                b.year,
                b.budget_balance,
                COALESCE(SUM(t.amount), 0) AS spent
            FROM budget b
            LEFT JOIN account a
                ON a.user_id = b.user_id
            LEFT JOIN transactions t
                ON t.account_id = a.account_id
               AND t.transaction_time >= TO_DATE(TRIM(b.month) || ' ' || b.year, 'FMMonth YYYY')
               AND t.transaction_time < TO_DATE(TRIM(b.month) || ' ' || b.year, 'FMMonth YYYY')
                                        + INTERVAL '1 month'
               AND t.transaction_time < CURRENT_TIMESTAMP
            WHERE b.user_id = %s
            GROUP BY b.budget_id, b.month, b.year, b.budget_balance
            ORDER BY b.year DESC, TO_DATE(TRIM(b.month), 'FMMonth') DESC;
        """, (user_id,))

    def save_budget(self, user_id, year, month, amount):
        """Update the budget for that month if it exists, otherwise insert it."""
        month_name = MONTH_NAMES[month - 1]

        existing = self.fetch_one("""
            SELECT budget_id
            FROM budget
            WHERE user_id = %s
              AND year = %s
              AND LOWER(TRIM(month)) = LOWER(%s)
            ORDER BY budget_id DESC
            LIMIT 1;
        """, (user_id, year, month_name))

        if existing:
            self.conn.execute("""
                UPDATE budget
                SET budget_balance = %s
                WHERE budget_id = %s;
            """, (amount, existing[0]))
        else:
            self.conn.execute("""
                INSERT INTO budget (user_id, budget_balance, month, year)
                VALUES (%s, %s, %s, %s);
            """, (user_id, amount, month_name, year))

    def monthly_history(self, user_id):
        return self.fetch_all("""
            WITH spending AS (
                SELECT
                    DATE_TRUNC('month', t.transaction_time)::date AS month_start,
                    SUM(t.amount) AS spent
                FROM transactions t
                JOIN account a
                    ON t.account_id = a.account_id
                WHERE a.user_id = %s
                  AND t.transaction_time < CURRENT_TIMESTAMP
                GROUP BY 1
            ),
            budgets AS (
                SELECT
                    TO_DATE(TRIM(month) || ' ' || year, 'FMMonth YYYY') AS month_start,
                    MAX(budget_balance) AS budget
                FROM budget
                WHERE user_id = %s
                GROUP BY 1
            )
            SELECT
                COALESCE(s.month_start, b.month_start) AS month_start,
                COALESCE(s.spent, 0) AS spent,
                COALESCE(b.budget, 0) AS budget
            FROM spending s
            FULL OUTER JOIN budgets b
                ON s.month_start = b.month_start
            ORDER BY month_start;
        """, (user_id, user_id))

    # Monthly spending ----------------------------------------------------

    def monthly_spending(self, user_id, year, month):
        """Total a user has spent in a month, from the start of the month until now."""
        today = date.today()

        if (year, month) == (today.year, today.month):
            return float(self.fetch_one("""
                SELECT COALESCE(SUM(t.amount), 0) -- Adds monthly amount or returns 0
                FROM transactions t
                JOIN account a ON t.account_id = a.account_id -- Joins tables based on account_id so we can get transactions based on accounts
                WHERE a.user_id = %s
                AND t.transaction_time >= date_trunc('month', CURRENT_TIMESTAMP) -- gets beginning of the current month
                AND t.transaction_time < CURRENT_TIMESTAMP -- gets range of transactions from beginning of month till today
            """, (user_id,))[0])

        # Any other month: same query, starting at the chosen month instead of the current one
        start, end = month_bounds(year, month)

        return float(self.fetch_one("""
            SELECT COALESCE(SUM(t.amount), 0)
            FROM transactions t
            JOIN account a ON t.account_id = a.account_id
            WHERE a.user_id = %s
            AND t.transaction_time >= %s
            AND t.transaction_time < LEAST(%s::timestamp, CURRENT_TIMESTAMP)
        """, (user_id, start, end))[0])

    # Transactions --------------------------------------------------------

    def transactions(self, user_id, start, end, account_id=None, search=""):
        pattern = f"%{search.strip()}%"

        return self.fetch_all("""
            SELECT
                t.transaction_id,
                t.transaction_time,
                t.account_id,
                t.merchant,
                t.description,
                t.amount
            FROM transactions t
            JOIN account a
                ON t.account_id = a.account_id
            WHERE a.user_id = %s
              AND t.transaction_time >= %s
              AND t.transaction_time < %s
              AND (%s::int IS NULL OR t.account_id = %s::int)
              AND (
                  COALESCE(t.merchant, '') ILIKE %s
                  OR COALESCE(t.description, '') ILIKE %s
              )
            ORDER BY t.transaction_time DESC;
        """, (user_id, start, end, account_id, account_id, pattern, pattern))

    def add_transaction(self, account_id, amount, description, merchant, when):
        self.conn.execute("""
            INSERT INTO transactions (
                account_id,
                amount,
                description,
                merchant,
                transaction_time
            )
            VALUES (%s, %s, %s, %s, %s);
        """, (account_id, amount, description, merchant, when))

    def delete_transaction(self, user_id, transaction_id):
        self.conn.execute("""
            DELETE FROM transactions t
            USING account a
            WHERE t.account_id = a.account_id
              AND a.user_id = %s
              AND t.transaction_id = %s;
        """, (user_id, transaction_id))

    # All users -----------------------------------------------------------

    def all_users_summary(self, year, month):
        start, end = month_bounds(year, month)

        return self.fetch_all("""
            SELECT
                u.user_id,
                u.username,
                COALESCE(b.budget_balance, 0) AS budget,
                COALESCE(s.spent, 0) AS spent,
                COALESCE(s.transaction_count, 0) AS transaction_count
            FROM users u
            LEFT JOIN LATERAL (
                SELECT budget_balance
                FROM budget
                WHERE user_id = u.user_id
                  AND year = %s
                  AND LOWER(TRIM(month)) = LOWER(%s)
                ORDER BY budget_id DESC
                LIMIT 1
            ) b ON TRUE
            LEFT JOIN (
                SELECT
                    a.user_id,
                    SUM(t.amount) AS spent,
                    COUNT(*) AS transaction_count
                FROM transactions t
                JOIN account a
                    ON t.account_id = a.account_id
                WHERE t.transaction_time >= %s
                  AND t.transaction_time < %s
                  AND t.transaction_time < CURRENT_TIMESTAMP
                GROUP BY a.user_id
            ) s ON s.user_id = u.user_id
            ORDER BY u.user_id;
        """, (year, MONTH_NAMES[month - 1], start, end))


# ---------------------------------------------------------------------------
# Reusable widgets
# ---------------------------------------------------------------------------

class Cell(QTableWidgetItem):
    """Table item that displays formatted text but sorts by the raw value."""

    def __init__(self, value, kind="text"):
        if value is None:
            text = "—"
        elif kind == "money":
            text = money(value)
        elif kind == "datetime":
            text = value.strftime("%Y-%m-%d %H:%M")
        elif kind == "percent":
            text = f"{value:.0%}"
        else:
            text = str(value)

        super().__init__(text)
        self.sort_value = value
        self.setFlags(self.flags() & ~Qt.ItemFlag.ItemIsEditable)

        if kind in ("money", "int", "percent"):
            self.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)

        if kind == "percent" and value is not None:
            self.setForeground(QColor(usage_color(value)))

    def __lt__(self, other):
        mine, theirs = self.sort_value, getattr(other, "sort_value", None)

        if mine is None or theirs is None:
            return mine is None and theirs is not None

        try:
            return mine < theirs
        except TypeError:
            return str(mine) < str(theirs)


def make_table(headers, sort_column=0, sort_order=Qt.SortOrder.AscendingOrder):
    table = QTableWidget(0, len(headers))
    table.setHorizontalHeaderLabels(headers)
    table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
    table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
    table.setAlternatingRowColors(True)
    table.verticalHeader().setVisible(False)
    table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
    table.setSortingEnabled(True)
    table.sortByColumn(sort_column, sort_order)
    return table


def fill_table(table, rows):
    """rows is a list of lists of (value, kind) tuples."""
    table.setSortingEnabled(False)
    table.setRowCount(len(rows))

    for row_index, row in enumerate(rows):
        for column_index, (value, kind) in enumerate(row):
            table.setItem(row_index, column_index, Cell(value, kind))

    table.setSortingEnabled(True)


class StatCard(QFrame):
    def __init__(self, title):
        super().__init__()
        self.setObjectName("card")
        self.setStyleSheet(
            "QFrame#card { border: 1px solid palette(mid); border-radius: 8px; }"
        )

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 12, 16, 12)

        self.title_label = QLabel(title)
        self.title_label.setStyleSheet("color: palette(placeholder-text);")

        self.value_label = QLabel("—")
        value_font = QFont()
        value_font.setPointSize(22)
        value_font.setBold(True)
        self.value_label.setFont(value_font)

        layout.addWidget(self.title_label)
        layout.addWidget(self.value_label)

    def set_value(self, text, color=None):
        self.value_label.setText(text)
        self.value_label.setStyleSheet(f"color: {color};" if color else "")


class ChartPanel(QChartView):
    """A chart view whose chart is rebuilt on every refresh."""

    def __init__(self):
        super().__init__()
        self.setRenderHint(QPainter.RenderHint.Antialiasing)
        self.setMinimumHeight(260)

    def new_chart(self, title):
        chart = QChart()
        chart.setTitle(title)
        chart.setTheme(
            QChart.ChartTheme.ChartThemeDark if is_dark_mode()
            else QChart.ChartTheme.ChartThemeLight
        )
        chart.setBackgroundRoundness(8)
        chart.setMargins(QMargins(6, 6, 6, 6))
        chart.setAnimationOptions(QChart.AnimationOption.SeriesAnimations)
        return chart

    def show_chart(self, chart):
        old_chart = self.chart()
        self.setChart(chart)

        if old_chart is not None:
            old_chart.deleteLater()

    def show_empty(self, title, message="No data"):
        chart = self.new_chart(f"{title} — {message}")
        chart.legend().hide()
        self.show_chart(chart)


def attach_bar_tooltip(bar_set, labels):
    bar_set.hovered.connect(
        lambda status, index: QToolTip.showText(
            QCursor.pos(),
            f"{labels[index]}\n{bar_set.label()}: {money(bar_set.at(index))}"
        ) if status else QToolTip.hideText()
    )


def grouped_bar_chart(panel, title, categories, series_values):
    """series_values: list of (label, color, values)."""
    chart = panel.new_chart(title)
    series = QBarSeries()

    for label, color, values in series_values:
        bar_set = QBarSet(label)
        bar_set.setColor(QColor(color))
        bar_set.append([float(value) for value in values])
        attach_bar_tooltip(bar_set, categories)
        series.append(bar_set)

    chart.addSeries(series)

    x_axis = QBarCategoryAxis()
    x_axis.append(categories)
    chart.addAxis(x_axis, Qt.AlignmentFlag.AlignBottom)
    series.attachAxis(x_axis)

    max_value = max((float(v) for _, _, values in series_values for v in values), default=0)
    y_axis = QValueAxis()
    y_axis.setRange(0, max_value * 1.1 or 1)
    y_axis.setLabelFormat("$%.0f")
    y_axis.applyNiceNumbers()
    chart.addAxis(y_axis, Qt.AlignmentFlag.AlignLeft)
    series.attachAxis(y_axis)

    chart.legend().setAlignment(Qt.AlignmentFlag.AlignBottom)
    panel.show_chart(chart)


# ---------------------------------------------------------------------------
# Dialogs
# ---------------------------------------------------------------------------

class TransactionDialog(QDialog):
    def __init__(self, parent, account_ids, default_date):
        super().__init__(parent)
        self.setWindowTitle("Add Transaction")
        self.setMinimumWidth(360)

        self.account_combo = QComboBox()
        for account_id in account_ids:
            self.account_combo.addItem(f"Account {account_id}", account_id)

        self.amount_input = QDoubleSpinBox()
        self.amount_input.setRange(0.01, 1_000_000)
        self.amount_input.setDecimals(2)
        self.amount_input.setPrefix("$ ")

        self.merchant_input = QLineEdit()
        self.merchant_input.setMaxLength(50)

        self.description_input = QLineEdit()
        self.description_input.setMaxLength(50)

        self.time_input = QDateTimeEdit(
            QDateTime(
                QDate(default_date.year, default_date.month, default_date.day),
                QTime.currentTime()
            )
        )
        self.time_input.setCalendarPopup(True)
        self.time_input.setDisplayFormat("yyyy-MM-dd HH:mm")

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self.validate)
        buttons.rejected.connect(self.reject)

        form = QFormLayout(self)
        form.addRow("Account", self.account_combo)
        form.addRow("Amount", self.amount_input)
        form.addRow("Merchant", self.merchant_input)
        form.addRow("Description", self.description_input)
        form.addRow("Date / time", self.time_input)
        form.addRow(buttons)

    def validate(self):
        if not self.merchant_input.text().strip():
            QMessageBox.warning(self, "Missing merchant", "Merchant is required.")
            return

        self.accept()

    def values(self):
        return (
            self.account_combo.currentData(),
            self.amount_input.value(),
            self.description_input.text().strip(),
            self.merchant_input.text().strip(),
            self.time_input.dateTime().toPython()
        )


# ---------------------------------------------------------------------------
# Tabs
# ---------------------------------------------------------------------------

class OverviewTab(QWidget):
    def __init__(self, window):
        super().__init__()
        self.window = window

        self.budget_card = StatCard("Monthly Budget")
        self.spent_card = StatCard("Spent")
        self.remaining_card = StatCard("Remaining")
        self.count_card = StatCard("Transactions")

        cards = QHBoxLayout()
        for card in (self.budget_card, self.spent_card, self.remaining_card, self.count_card):
            cards.addWidget(card)

        self.progress = QProgressBar()
        self.progress.setRange(0, 100)
        self.progress.setFixedHeight(22)

        self.status_label = QLabel()

        self.cumulative_chart = ChartPanel()
        self.merchant_chart = ChartPanel()
        self.history_chart = ChartPanel()

        charts = QGridLayout()
        charts.addWidget(self.cumulative_chart, 0, 0)
        charts.addWidget(self.merchant_chart, 0, 1)
        charts.addWidget(self.history_chart, 1, 0, 1, 2)

        layout = QVBoxLayout(self)
        layout.addLayout(cards)
        layout.addWidget(QLabel("<b>Budget progress</b>"))
        layout.addWidget(self.progress)
        layout.addWidget(self.status_label)
        layout.addLayout(charts, stretch=1)

    def refresh(self):
        db, user_id = self.window.db, self.window.user_id
        year, month = self.window.period
        month_label = f"{MONTH_NAMES[month - 1]} {year}"
        start, end = month_bounds(year, month)

        budget = db.budget_for(user_id, year, month)
        rows = db.transactions(user_id, start, spending_end(end))
        spent = db.monthly_spending(user_id, year, month)
        remaining = budget - spent

        self.budget_card.set_value(money(budget))
        self.spent_card.set_value(money(spent))
        self.remaining_card.set_value(money(remaining), GREEN if remaining >= 0 else RED)
        self.count_card.set_value(str(len(rows)))

        if budget > 0:
            used = spent / budget
            color = usage_color(used)
            self.progress.setValue(min(int(used * 100), 100))
            self.progress.setFormat(f"{used:.0%} of budget used")
            self.progress.setStyleSheet(
                "QProgressBar { border: 1px solid palette(mid); border-radius: 5px;"
                " text-align: center; }"
                f"QProgressBar::chunk {{ background-color: {color}; border-radius: 5px; }}"
            )

            if used > 1:
                self.status_label.setText(f"⚠️ Over budget by {money(-remaining)}.")
            elif used > 0.8:
                self.status_label.setText("⚠️ More than 80% of this month's budget is used.")
            else:
                self.status_label.setText(f"✅ On track — {money(remaining)} left for {month_label}.")
        else:
            self.progress.setValue(0)
            self.progress.setFormat("No budget")
            self.progress.setStyleSheet("")
            self.status_label.setText(
                f"No budget set for {month_label}. Add one in the Budgets tab."
            )

        self.draw_cumulative(rows, budget, start, end)
        self.draw_merchants(rows)
        self.draw_history(db.monthly_history(user_id))

    def draw_cumulative(self, rows, budget, start, end):
        title = "Cumulative spending"

        if not rows:
            self.cumulative_chart.show_empty(title, "no transactions this month")
            return

        chart = self.cumulative_chart.new_chart(title)

        spending = QLineSeries()
        spending.setName("Spent")
        spending.setPointsVisible(True)
        spending.setPen(QPen(QColor(BLUE), 2.5))

        total = 0.0
        spending.append(to_msecs(start), 0)
        for row in sorted(rows, key=lambda row: row[1]):
            total += float(row[5] or 0)
            spending.append(to_msecs(row[1]), total)

        spending.hovered.connect(
            lambda point, state: QToolTip.showText(
                QCursor.pos(),
                f"{QDateTime.fromMSecsSinceEpoch(int(point.x())).toString('MMM d')}\n"
                f"Total: {money(point.y())}"
            ) if state else QToolTip.hideText()
        )
        chart.addSeries(spending)

        series_list = [spending]

        if budget > 0:
            budget_line = QLineSeries()
            budget_line.setName("Budget")
            budget_pen = QPen(QColor(RED), 2)
            budget_pen.setStyle(Qt.PenStyle.DashLine)
            budget_line.setPen(budget_pen)
            budget_line.append(to_msecs(start), budget)
            budget_line.append(to_msecs(end), budget)
            chart.addSeries(budget_line)
            series_list.append(budget_line)

        x_axis = QDateTimeAxis()
        x_axis.setFormat("MMM d")
        x_axis.setRange(
            QDateTime.fromMSecsSinceEpoch(to_msecs(start)),
            QDateTime.fromMSecsSinceEpoch(to_msecs(end))
        )
        chart.addAxis(x_axis, Qt.AlignmentFlag.AlignBottom)

        y_axis = QValueAxis()
        y_axis.setRange(0, max(total, budget) * 1.1 or 1)
        y_axis.setLabelFormat("$%.0f")
        y_axis.applyNiceNumbers()
        chart.addAxis(y_axis, Qt.AlignmentFlag.AlignLeft)

        for series in series_list:
            series.attachAxis(x_axis)
            series.attachAxis(y_axis)

        chart.legend().setAlignment(Qt.AlignmentFlag.AlignBottom)
        self.cumulative_chart.show_chart(chart)

    def draw_merchants(self, rows):
        title = "Spending by merchant"

        if not rows:
            self.merchant_chart.show_empty(title, "no transactions this month")
            return

        totals = {}
        for row in rows:
            merchant = row[3] or "Unknown"
            totals[merchant] = totals.get(merchant, 0) + float(row[5] or 0)

        # Horizontal bars draw bottom-up, so sort ascending to put the largest on top
        ordered = sorted(totals.items(), key=lambda item: item[1])
        merchants = [merchant for merchant, _ in ordered]

        chart = self.merchant_chart.new_chart(title)
        bar_set = QBarSet("Spent")
        bar_set.setColor(QColor(BLUE))
        bar_set.append([amount for _, amount in ordered])
        attach_bar_tooltip(bar_set, merchants)

        series = QHorizontalBarSeries()
        series.append(bar_set)
        chart.addSeries(series)

        y_axis = QBarCategoryAxis()
        y_axis.append(merchants)
        chart.addAxis(y_axis, Qt.AlignmentFlag.AlignLeft)
        series.attachAxis(y_axis)

        x_axis = QValueAxis()
        x_axis.setRange(0, max(totals.values()) * 1.1)
        x_axis.setLabelFormat("$%.0f")
        x_axis.applyNiceNumbers()
        chart.addAxis(x_axis, Qt.AlignmentFlag.AlignBottom)
        series.attachAxis(x_axis)

        chart.legend().hide()
        self.merchant_chart.show_chart(chart)

    def draw_history(self, history):
        title = "Monthly spending vs budget"

        if not history:
            self.history_chart.show_empty(title)
            return

        grouped_bar_chart(
            self.history_chart,
            title,
            [month_start.strftime("%b %Y") for month_start, _, _ in history],
            [
                ("Budget", "#9aa5b1", [budget for _, _, budget in history]),
                ("Spent", BLUE, [spent for _, spent, _ in history])
            ]
        )


class TransactionsTab(QWidget):
    def __init__(self, window):
        super().__init__()
        self.window = window

        self.from_date = QDateEdit()
        self.to_date = QDateEdit()
        for editor in (self.from_date, self.to_date):
            editor.setCalendarPopup(True)
            editor.setDisplayFormat("yyyy-MM-dd")
            editor.dateChanged.connect(self.refresh)

        self.account_filter = QComboBox()
        self.account_filter.currentIndexChanged.connect(self.refresh)

        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText("Search merchant or description…")
        self.search_input.setClearButtonEnabled(True)
        self.search_input.textChanged.connect(self.refresh)

        filters = QHBoxLayout()
        filters.addWidget(QLabel("From"))
        filters.addWidget(self.from_date)
        filters.addWidget(QLabel("To"))
        filters.addWidget(self.to_date)
        filters.addWidget(self.account_filter)
        filters.addWidget(self.search_input, stretch=1)

        self.table = make_table(
            ["ID", "Date", "Account", "Merchant", "Description", "Amount"],
            sort_column=1,
            sort_order=Qt.SortOrder.DescendingOrder
        )

        self.summary_label = QLabel()

        add_button = QPushButton("➕ Add Transaction")
        add_button.clicked.connect(self.add_transaction)

        delete_button = QPushButton("🗑 Delete Selected")
        delete_button.clicked.connect(self.delete_transaction)

        export_button = QPushButton("Export CSV…")
        export_button.clicked.connect(self.export_csv)

        actions = QHBoxLayout()
        actions.addWidget(self.summary_label, stretch=1)
        actions.addWidget(export_button)
        actions.addWidget(delete_button)
        actions.addWidget(add_button)

        layout = QVBoxLayout(self)
        layout.addLayout(filters)
        layout.addWidget(self.table, stretch=1)
        layout.addLayout(actions)

        self.rows = []

    def reset_filters(self):
        """Called when the user or month changes."""
        year, month = self.window.period
        start, end = month_bounds(year, month)

        for widget in (self.from_date, self.to_date, self.account_filter, self.search_input):
            widget.blockSignals(True)

        self.from_date.setDate(QDate(start.year, start.month, start.day))
        last_day = QDate(end.year, end.month, end.day).addDays(-1)
        self.to_date.setDate(min(last_day, QDate.currentDate()))

        self.account_filter.clear()
        self.account_filter.addItem("All accounts", None)
        for account_id in self.window.account_ids:
            self.account_filter.addItem(f"Account {account_id}", account_id)

        self.search_input.clear()

        for widget in (self.from_date, self.to_date, self.account_filter, self.search_input):
            widget.blockSignals(False)

    def refresh(self):
        start = self.from_date.date().toPython()
        end = self.to_date.date().addDays(1).toPython()

        try:
            self.rows = self.window.db.transactions(
                self.window.user_id,
                start,
                end,
                self.account_filter.currentData(),
                self.search_input.text()
            )
        except psycopg.Error as error:
            show_error(self, error)
            return

        fill_table(self.table, [
            [
                (transaction_id, "int"),
                (when, "datetime"),
                (account_id, "int"),
                (merchant, "text"),
                (description, "text"),
                (amount, "money")
            ]
            for transaction_id, when, account_id, merchant, description, amount in self.rows
        ])

        total = sum(float(row[5] or 0) for row in self.rows)
        average = total / len(self.rows) if self.rows else 0
        self.summary_label.setText(
            f"{len(self.rows)} transactions · Total {money(total)} · Average {money(average)}"
        )

    def selected_transaction_id(self):
        selected = self.table.selectionModel().selectedRows()

        if not selected:
            return None

        return self.table.item(selected[0].row(), 0).sort_value

    def add_transaction(self):
        if not self.window.account_ids:
            QMessageBox.information(
                self, "No account", "This user has no account. Open one in the Accounts tab."
            )
            return

        dialog = TransactionDialog(self, self.window.account_ids, self.from_date.date().toPython())

        if dialog.exec() != QDialog.DialogCode.Accepted:
            return

        try:
            self.window.db.add_transaction(*dialog.values())
        except psycopg.Error as error:
            show_error(self, error)
            return

        self.window.reload_user()

    def delete_transaction(self):
        transaction_id = self.selected_transaction_id()

        if transaction_id is None:
            QMessageBox.information(self, "Delete", "Select a transaction first.")
            return

        answer = QMessageBox.question(
            self,
            "Delete transaction",
            f"Delete transaction #{transaction_id}? This cannot be undone."
        )

        if answer != QMessageBox.StandardButton.Yes:
            return

        try:
            self.window.db.delete_transaction(self.window.user_id, transaction_id)
        except psycopg.Error as error:
            show_error(self, error)
            return

        self.window.reload_user()

    def export_csv(self):
        path, _ = QFileDialog.getSaveFileName(
            self,
            "Export transactions",
            f"transactions_{self.window.username}.csv",
            "CSV files (*.csv)"
        )

        if not path:
            return

        with open(path, "w", newline="") as file:
            writer = csv.writer(file)
            writer.writerow(["ID", "Date", "Account", "Merchant", "Description", "Amount"])
            writer.writerows(self.rows)


class BudgetsTab(QWidget):
    def __init__(self, window):
        super().__init__()
        self.window = window

        self.table = make_table(
            ["ID", "Month", "Year", "Budget", "Spent", "Remaining", "Used"],
            sort_order=Qt.SortOrder.DescendingOrder
        )

        self.month_input = QComboBox()
        self.month_input.addItems(MONTH_NAMES)

        self.year_input = QSpinBox()
        self.year_input.setRange(2000, 2100)

        self.amount_input = QDoubleSpinBox()
        self.amount_input.setRange(0, 1_000_000)
        self.amount_input.setDecimals(2)
        self.amount_input.setSingleStep(50)
        self.amount_input.setPrefix("$ ")

        save_button = QPushButton("Save Budget")
        save_button.clicked.connect(self.save_budget)

        form = QHBoxLayout()
        form.addWidget(QLabel("<b>Set budget</b>"))
        form.addWidget(self.month_input)
        form.addWidget(self.year_input)
        form.addWidget(self.amount_input)
        form.addWidget(save_button)
        form.addStretch(1)

        hint = QLabel("Saving updates the budget if one already exists for that month, otherwise creates it.")
        hint.setStyleSheet("color: palette(placeholder-text);")

        layout = QVBoxLayout(self)
        layout.addWidget(self.table, stretch=1)
        layout.addLayout(form)
        layout.addWidget(hint)

    def refresh(self):
        year, month = self.window.period
        self.month_input.setCurrentIndex(month - 1)
        self.year_input.setValue(year)
        self.amount_input.setValue(self.window.db.budget_for(self.window.user_id, year, month))

        rows = []
        for budget_id, month_name, budget_year, budget, spent in self.window.db.budget_history(
            self.window.user_id
        ):
            budget = float(budget or 0)
            spent = float(spent or 0)
            rows.append([
                (budget_id, "int"),
                (month_name, "text"),
                (budget_year, "int"),
                (budget, "money"),
                (spent, "money"),
                (budget - spent, "money"),
                (spent / budget if budget else None, "percent")
            ])

        fill_table(self.table, rows)

    def save_budget(self):
        try:
            self.window.db.save_budget(
                self.window.user_id,
                self.year_input.value(),
                self.month_input.currentIndex() + 1,
                self.amount_input.value()
            )
        except psycopg.Error as error:
            show_error(self, error)
            return

        self.window.reload_user()


class AccountsTab(QWidget):
    def __init__(self, window):
        super().__init__()
        self.window = window

        self.table = make_table(["Account", "Balance", "Transactions", "Total Spent", "Last Transaction"])

        open_button = QPushButton("➕ Open Account")
        open_button.clicked.connect(self.open_account)

        balance_button = QPushButton("Update Balance of Selected")
        balance_button.clicked.connect(self.update_balance)

        actions = QHBoxLayout()
        actions.addStretch(1)
        actions.addWidget(balance_button)
        actions.addWidget(open_button)

        layout = QVBoxLayout(self)
        layout.addWidget(self.table, stretch=1)
        layout.addLayout(actions)

    def refresh(self):
        fill_table(self.table, [
            [
                (account_id, "int"),
                (balance, "money"),
                (count, "int"),
                (spent, "money"),
                (last_transaction, "datetime")
            ]
            for account_id, balance, count, spent, last_transaction in self.window.accounts
        ])

    def open_account(self):
        balance, ok = QInputDialog.getDouble(
            self, "Open Account", "Starting balance ($):", 0, 0, 10_000_000, 2
        )

        if not ok:
            return

        try:
            self.window.db.add_account(self.window.user_id, balance)
        except psycopg.Error as error:
            show_error(self, error)
            return

        self.window.reload_user()

    def update_balance(self):
        selected = self.table.selectionModel().selectedRows()

        if not selected:
            QMessageBox.information(self, "Update balance", "Select an account first.")
            return

        account_id = self.table.item(selected[0].row(), 0).sort_value
        current = self.table.item(selected[0].row(), 1).sort_value or 0

        balance, ok = QInputDialog.getDouble(
            self,
            "Update Balance",
            f"New balance for account {account_id} ($):",
            float(current),
            -10_000_000,
            10_000_000,
            2
        )

        if not ok:
            return

        try:
            self.window.db.update_balance(self.window.user_id, account_id, balance)
        except psycopg.Error as error:
            show_error(self, error)
            return

        self.window.reload_user()


class AllUsersTab(QWidget):
    def __init__(self, window):
        super().__init__()
        self.window = window

        self.totals_label = QLabel()
        self.table = make_table(["ID", "User", "Budget", "Spent", "Transactions", "Remaining", "Used"])
        self.chart = ChartPanel()

        layout = QVBoxLayout(self)
        layout.addWidget(self.totals_label)
        layout.addWidget(self.table, stretch=1)
        layout.addWidget(self.chart, stretch=1)

    def refresh(self):
        year, month = self.window.period
        summary = self.window.db.all_users_summary(year, month)

        rows = []
        for user_id, username, budget, spent, count in summary:
            budget = float(budget or 0)
            spent = float(spent or 0)
            rows.append([
                (user_id, "int"),
                (username, "text"),
                (budget, "money"),
                (spent, "money"),
                (count, "int"),
                (budget - spent, "money"),
                (spent / budget if budget else None, "percent")
            ])

        fill_table(self.table, rows)

        total_budget = sum(float(row[2] or 0) for row in summary)
        total_spent = sum(float(row[3] or 0) for row in summary)
        self.totals_label.setText(
            f"<b>{MONTH_NAMES[month - 1]} {year}</b> · {len(summary)} users · "
            f"Total budgeted {money(total_budget)} · Total spent {money(total_spent)}"
        )

        grouped_bar_chart(
            self.chart,
            "Budget vs spent by user",
            [row[1] for row in summary],
            [
                ("Budget", "#9aa5b1", [row[2] for row in summary]),
                ("Spent", BLUE, [row[3] for row in summary])
            ]
        )


# ---------------------------------------------------------------------------
# Main window
# ---------------------------------------------------------------------------

class MainWindow(QMainWindow):
    def __init__(self, db):
        super().__init__()
        self.db = db
        self.user_id = None
        self.username = ""
        self.period = (date.today().year, date.today().month)
        self.accounts = []
        self.account_ids = []

        self.setWindowTitle("Personal Finance Tracker")
        self.resize(1200, 820)

        title = QLabel("💰 Personal Finance Tracker")
        title_font = QFont()
        title_font.setPointSize(18)
        title_font.setBold(True)
        title.setFont(title_font)

        self.user_combo = QComboBox()
        self.user_combo.setMinimumWidth(180)
        self.user_combo.currentIndexChanged.connect(self.on_user_changed)

        self.month_combo = QComboBox()
        self.month_combo.setMinimumWidth(150)
        self.month_combo.currentIndexChanged.connect(self.on_month_changed)

        add_user_button = QPushButton("➕ Add User")
        add_user_button.clicked.connect(self.add_user)

        refresh_button = QPushButton("⟳ Refresh")
        refresh_button.clicked.connect(self.reload_user)

        header = QHBoxLayout()
        header.addWidget(title)
        header.addStretch(1)
        header.addWidget(QLabel("User"))
        header.addWidget(self.user_combo)
        header.addWidget(QLabel("Month"))
        header.addWidget(self.month_combo)
        header.addWidget(add_user_button)
        header.addWidget(refresh_button)

        self.overview_tab = OverviewTab(self)
        self.transactions_tab = TransactionsTab(self)
        self.budgets_tab = BudgetsTab(self)
        self.accounts_tab = AccountsTab(self)
        self.all_users_tab = AllUsersTab(self)

        self.tabs = QTabWidget()
        self.tabs.addTab(self.overview_tab, "📊 Overview")
        self.tabs.addTab(self.transactions_tab, "🧾 Transactions")
        self.tabs.addTab(self.budgets_tab, "🎯 Budgets")
        self.tabs.addTab(self.accounts_tab, "🏦 Accounts")
        self.tabs.addTab(self.all_users_tab, "👥 All Users")

        central = QWidget()
        layout = QVBoxLayout(central)
        layout.addLayout(header)
        layout.addWidget(self.tabs, stretch=1)
        self.setCentralWidget(central)

        self.statusBar().showMessage("Connected to finance_tracker on localhost:5432")

        self.load_users()

    # Selection -----------------------------------------------------------

    def load_users(self, select_user_id=None):
        users = self.db.users()

        self.user_combo.blockSignals(True)
        self.user_combo.clear()
        for user_id, username in users:
            self.user_combo.addItem(f"{username} (ID {user_id})", (user_id, username))
        self.user_combo.blockSignals(False)

        if not users:
            QMessageBox.warning(self, "No users", "No users found in the database.")
            return

        index = 0
        if select_user_id is not None:
            index = next(
                (i for i, (user_id, _) in enumerate(users) if user_id == select_user_id), 0
            )

        self.user_combo.setCurrentIndex(index)
        self.on_user_changed()

    def on_user_changed(self):
        data = self.user_combo.currentData()
        if data is None:
            return

        self.user_id, self.username = data
        self.reload_user(keep_period=False)

    def on_month_changed(self):
        period = self.month_combo.currentData()
        if period is None or period == self.period:
            return

        self.period = period
        self.transactions_tab.reset_filters()
        self.refresh_tabs()

    def reload_user(self, keep_period=True):
        """Re-read everything for the current user (after any write, or on refresh)."""
        try:
            periods = self.db.periods(self.user_id)
            self.accounts = self.db.accounts(self.user_id)
        except psycopg.Error as error:
            show_error(self, error)
            return

        self.account_ids = [row[0] for row in self.accounts]

        if not keep_period or self.period not in periods:
            self.period = periods[0]

        self.month_combo.blockSignals(True)
        self.month_combo.clear()
        for year, month in periods:
            self.month_combo.addItem(f"{MONTH_NAMES[month - 1]} {year}", (year, month))
        self.month_combo.setCurrentIndex(periods.index(self.period))
        self.month_combo.blockSignals(False)

        if not keep_period:
            self.transactions_tab.reset_filters()
        else:
            self.refresh_account_filter()

        self.refresh_tabs()

    def refresh_account_filter(self):
        combo = self.transactions_tab.account_filter
        current = combo.currentData()

        combo.blockSignals(True)
        combo.clear()
        combo.addItem("All accounts", None)
        for account_id in self.account_ids:
            combo.addItem(f"Account {account_id}", account_id)
        index = combo.findData(current)
        combo.setCurrentIndex(max(index, 0))
        combo.blockSignals(False)

    def refresh_tabs(self):
        try:
            self.overview_tab.refresh()
            self.transactions_tab.refresh()
            self.budgets_tab.refresh()
            self.accounts_tab.refresh()
            self.all_users_tab.refresh()
        except psycopg.Error as error:
            show_error(self, error)

    # Actions -------------------------------------------------------------

    def add_user(self):
        username, ok = QInputDialog.getText(self, "Add User", "Username:")
        username = username.strip()

        if not ok or not username:
            return

        try:
            user_id = self.db.add_user(username[:50])
        except psycopg.Error as error:
            show_error(self, error)
            return

        self.statusBar().showMessage(f"Created user {username} (ID {user_id}) with one account.")
        self.load_users(select_user_id=user_id)


def main():
    app = QApplication(sys.argv)
    app.setApplicationName("Personal Finance Tracker")

    try:
        db = Database()
    except psycopg.Error as error:
        QMessageBox.critical(None, "Connection failed", f"Could not connect to PostgreSQL:\n{error}")
        sys.exit(1)

    window = MainWindow(db)
    window.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
