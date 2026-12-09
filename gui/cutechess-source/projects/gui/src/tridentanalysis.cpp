// SPDX-License-Identifier: GPL-3.0-or-later
// Copyright (C) 2026 Mark Ivanovskyy

#include "tridentanalysis.h"
#include "tridentuci.h"
#include "cutechessapp.h"

#include <QCheckBox>
#include <QComboBox>
#include <QDir>
#include <QFile>
#include <QFileDialog>
#include <QFileInfo>
#include <QHBoxLayout>
#include <QHeaderView>
#include <QLabel>
#include <QMap>
#include <QProgressBar>
#include <QPushButton>
#include <QSpinBox>
#include <QSplitter>
#include <QTableWidget>
#include <QTableWidgetItem>
#include <QTextStream>
#include <QTimer>
#include <QVBoxLayout>
#include <qcustomplot.h>

#include <board/board.h>
#include <board/boardfactory.h>
#include <board/move.h>
#include <chessgame.h>
#include <engineconfiguration.h>
#include <engineoption.h>
#include <enginemanager.h>
#include <pgngame.h>
#include <pgnstream.h>

#include <cmath>

namespace
{
QString fenField(const QString& fen, int index)
{
	const QStringList parts = fen.split(QLatin1Char(' '));
	return index < parts.size() ? parts.at(index) : QString();
}

double winPercent(double cp)
{
	cp = qBound(-1000.0, cp, 1000.0);
	return 50.0 + 50.0 * (2.0 / (1.0 + std::exp(-0.00368208 * cp)) - 1.0);
}

double moveAccuracy(double beforeCp, double afterCp)
{
	const double before = winPercent(beforeCp);
	const double after = winPercent(afterCp);
	const double drop = qMax(0.0, before - after);
	const double accuracy = 103.1668 * std::exp(-0.04354 * drop) - 3.1669;
	return qBound(0.0, accuracy, 100.0);
}

QString classify(double loss, bool bestMove)
{
	if (bestMove && loss < 10.0)
		return QStringLiteral("Best");
	if (loss <= 20.0)
		return QStringLiteral("Excellent");
	if (loss <= 50.0)
		return QStringLiteral("Good");
	if (loss <= 100.0)
		return QStringLiteral("Inaccuracy");
	if (loss <= 250.0)
		return QStringLiteral("Mistake");
	return QStringLiteral("Blunder");
}

QColor classColor(const QString& klass)
{
	if (klass == QLatin1String("Best"))
		return QColor(0x2f, 0x9e, 0x4f);
	if (klass == QLatin1String("Excellent"))
		return QColor(0x3c, 0xb8, 0x5a);
	if (klass == QLatin1String("Good"))
		return QColor(0x6a, 0xa8, 0x4f);
	if (klass == QLatin1String("Inaccuracy"))
		return QColor(0xd9, 0xa3, 0x1f);
	if (klass == QLatin1String("Mistake"))
		return QColor(0xe0, 0x7a, 0x1f);
	return QColor(0xd0, 0x3a, 0x2f);
}
}

TridentAnalysisDialog::TridentAnalysisDialog(ChessGame* game, QWidget* parent)
	: QDialog(parent),
	  m_engine(new QComboBox(this)),
	  m_engine2(new QComboBox(this)),
	  m_compare(new QCheckBox(tr("Compare"), this)),
	  m_depth(new QSpinBox(this)),
	  m_analyze(new QPushButton(tr("Analyze"), this)),
	  m_load(new QPushButton(tr("Load PGN..."), this)),
	  m_progress(new QProgressBar(this)),
	  m_status(new QLabel(this)),
	  m_summary(new QLabel(this)),
	  m_table(new QTableWidget(this)),
	  m_plot(new QCustomPlot(this)),
	  m_worker(nullptr),
	  m_worker2(nullptr),
	  m_pending(0)
{
	setWindowTitle(tr("Game analysis"));
	resize(940, 720);

	m_depth->setRange(6, 30);
	m_depth->setValue(14);
	m_depth->setPrefix(tr("Depth "));
	m_progress->setRange(0, 100);
	m_progress->setValue(0);
	m_progress->setTextVisible(false);
	m_status->setText(tr("Choose an engine and press Analyze."));
	m_status->setWordWrap(true);
	m_summary->setWordWrap(true);
	m_summary->setTextFormat(Qt::RichText);

	m_table->setColumnCount(6);
	m_table->setHorizontalHeaderLabels(
		{ tr("#"), tr("Move"), tr("Eval"), tr("Best"), tr("Class"), tr("Accuracy") });
	m_table->verticalHeader()->hide();
	m_table->setSelectionBehavior(QAbstractItemView::SelectRows);
	m_table->setEditTriggers(QAbstractItemView::NoEditTriggers);
	m_table->horizontalHeader()->setSectionResizeMode(0, QHeaderView::ResizeToContents);
	m_table->horizontalHeader()->setSectionResizeMode(1, QHeaderView::Stretch);
	m_table->horizontalHeader()->setSectionResizeMode(2, QHeaderView::ResizeToContents);
	m_table->horizontalHeader()->setSectionResizeMode(3, QHeaderView::Stretch);
	m_table->horizontalHeader()->setSectionResizeMode(4, QHeaderView::ResizeToContents);
	m_table->horizontalHeader()->setSectionResizeMode(5, QHeaderView::ResizeToContents);

	m_plot->setMinimumHeight(170);
	m_plot->xAxis->setLabel(tr("move"));
	m_plot->yAxis->setLabel(tr("eval (White)"));
	m_plot->yAxis->setRange(-10, 10);
	m_plot->setInteractions(QCP::iRangeDrag | QCP::iRangeZoom);

	auto top = new QHBoxLayout;
	top->addWidget(new QLabel(tr("Engine:"), this));
	top->addWidget(m_engine, 1);
	top->addWidget(m_depth);
	top->addWidget(m_analyze);
	top->addWidget(m_load);

	auto compareRow = new QHBoxLayout;
	compareRow->addWidget(m_compare);
	compareRow->addWidget(new QLabel(tr("Second engine:"), this));
	compareRow->addWidget(m_engine2, 1);
	m_engine2->setEnabled(false);
	m_compare->setToolTip(tr("Analyze the game with two engines and highlight "
		"where they disagree. The second engine is drawn dashed on the graph."));

	auto layout = new QVBoxLayout(this);
	layout->addLayout(top);
	layout->addLayout(compareRow);
	layout->addWidget(m_summary);
	layout->addWidget(m_plot, 1);
	layout->addWidget(m_table, 2);
	layout->addWidget(m_status);
	layout->addWidget(m_progress);

	auto manager = CuteChessApplication::instance()->engineManager();
	if (manager != nullptr)
	{
		int preferred = -1;
		for (const EngineConfiguration& cfg : manager->engines())
		{
			QStringList command;
			command << cfg.command();
			command << cfg.arguments();
			m_engines.append(qMakePair(cfg.name(), command));

			QStringList setup;
			bool hasHash = false;
			bool hasThreads = false;
			for (const EngineOption* option : cfg.options())
			{
				setup.append(QStringLiteral("setoption name %1 value %2")
					.arg(option->name(), option->value().toString()));
				if (option->name().compare(QLatin1String("Hash"),
							   Qt::CaseInsensitive) == 0)
					hasHash = true;
				if (option->name().compare(QLatin1String("Threads"),
							   Qt::CaseInsensitive) == 0)
					hasThreads = true;
			}
			if (!hasHash)
				setup.append(QStringLiteral("setoption name Hash value 32"));
			if (!hasThreads)
				setup.append(QStringLiteral("setoption name Threads value 1"));
			m_setups.append(setup);
			m_workDirs.append(cfg.workingDirectory());

			m_engine->addItem(cfg.name());
			m_engine2->addItem(cfg.name());
			if (cfg.name().contains(QLatin1String("trident"), Qt::CaseInsensitive))
				preferred = m_engines.size() - 1;
		}
		if (preferred >= 0)
			m_engine->setCurrentIndex(preferred);
		// Default the comparison engine to the first engine that differs.
		if (m_engine2->count() > 1)
			m_engine2->setCurrentIndex(preferred == 0 ? 1 : 0);
	}
	if (m_engines.isEmpty())
	{
		m_engine->addItem(tr("No engines configured"));
		m_engine2->addItem(tr("No engines configured"));
		m_compare->setEnabled(false);
		m_analyze->setEnabled(false);
		m_status->setText(tr("No engines are configured. Install one from "
			"Trident > Install Engines, then come back."));
	}

	connect(m_analyze, &QPushButton::clicked, this, &TridentAnalysisDialog::analyze);
	connect(m_load, &QPushButton::clicked, this, &TridentAnalysisDialog::loadPgn);
	connect(m_compare, &QCheckBox::toggled, this, &TridentAnalysisDialog::onCompareToggled);

	useGame(game);
}

TridentAnalysisDialog::~TridentAnalysisDialog()
{
	stopWorkers();
}

void TridentAnalysisDialog::stopWorkers()
{
	if (m_worker != nullptr)
	{
		m_worker->stop();
		m_worker->deleteLater();
		m_worker = nullptr;
	}
	if (m_worker2 != nullptr)
	{
		m_worker2->stop();
		m_worker2->deleteLater();
		m_worker2 = nullptr;
	}
	m_pending = 0;
}

void TridentAnalysisDialog::onCompareToggled(bool on)
{
	m_engine2->setEnabled(on);
}

void TridentAnalysisDialog::useGame(ChessGame* game)
{
	m_positions.clear();
	m_finalFen.clear();
	m_title = tr("Current game");
	if (game == nullptr)
		return;
	Chess::Board* board = Chess::BoardFactory::create(game->board()->variant());
	if (board == nullptr)
		return;
	if (!game->startingFen().isEmpty())
		board->setFenString(game->startingFen());
	QString fen = board->fenString();
	int fullmove = fenField(fen, 5).toInt();
	if (fullmove < 1)
		fullmove = 1;
	for (const Chess::Move& move : game->moves())
	{
		Position position;
		position.fen = fen;
		position.white = board->sideToMove() == Chess::Side::White;
		position.moveNo = fullmove;
		position.san = board->moveString(move, Chess::Board::StandardAlgebraic);
		position.uci = board->moveString(move, Chess::Board::LongAlgebraic);
		m_positions.append(position);
		board->makeMove(move);
		fen = board->fenString();
		if (!position.white)
			++fullmove;
	}
	m_finalFen = fen;
	delete board;
	if (!m_positions.isEmpty())
		m_status->setText(tr("%1 moves ready. Press Analyze.")
			.arg(m_positions.size()));
}

bool TridentAnalysisDialog::usePgn(const QString& text)
{
	QByteArray bytes = text.toUtf8();
	PgnStream stream(&bytes);
	PgnGame pgn;
	if (!pgn.read(stream) || pgn.moves().isEmpty())
		return false;
	Chess::Board* board = pgn.createBoard();
	if (board == nullptr)
		return false;
	m_positions.clear();
	QString fen = board->fenString();
	int fullmove = fenField(fen, 5).toInt();
	if (fullmove < 1)
		fullmove = 1;
	for (const PgnGame::MoveData& data : pgn.moves())
	{
		const Chess::Move move = board->moveFromGenericMove(data.move);
		if (move.isNull())
			break;
		Position position;
		position.fen = fen;
		position.white = board->sideToMove() == Chess::Side::White;
		position.moveNo = fullmove;
		position.san = data.moveString;
		position.uci = board->moveString(move, Chess::Board::LongAlgebraic);
		m_positions.append(position);
		board->makeMove(move);
		fen = board->fenString();
		if (!position.white)
			++fullmove;
	}
	m_finalFen = fen;
	delete board;
	const QString white = pgn.tagValue(QStringLiteral("White"));
	const QString black = pgn.tagValue(QStringLiteral("Black"));
	if (!white.isEmpty() || !black.isEmpty())
		m_title = QStringLiteral("%1 - %2").arg(white, black);
	return !m_positions.isEmpty();
}

void TridentAnalysisDialog::loadPgn()
{
	const QString path = QFileDialog::getOpenFileName(this, tr("Open a PGN game"),
		QString(), tr("PGN games (*.pgn);;All files (*)"));
	if (path.isEmpty())
		return;
	QFile file(path);
	if (!file.open(QIODevice::ReadOnly))
	{
		m_status->setText(tr("Could not open %1: %2").arg(path, file.errorString()));
		return;
	}
	const QString text = QString::fromUtf8(file.readAll());
	clearReport();
	if (!usePgn(text))
	{
		m_status->setText(tr("No readable game was found in that file."));
		return;
	}
	m_status->setText(tr("%1 moves from %2. Press Analyze.")
		.arg(m_positions.size()).arg(m_title));
}

void TridentAnalysisDialog::clearReport()
{
	m_report.clear();
	m_points.clear();
	m_points2.clear();
	m_table->setRowCount(0);
	m_summary->clear();
	m_plot->clearGraphs();
	m_plot->replot();
	m_progress->setValue(0);
	m_positions.clear();
	m_finalFen.clear();
}

void TridentAnalysisDialog::analyze()
{
	if (m_worker != nullptr || m_worker2 != nullptr)
	{
		stopWorkers();
		m_analyze->setText(tr("Analyze"));
		m_analyze->setEnabled(true);
		m_progress->setValue(0);
		m_status->setText(tr("Analysis stopped."));
		return;
	}
	if (m_positions.isEmpty())
	{
		m_status->setText(tr("There is no game to analyze yet."));
		return;
	}
	const int index = m_engine->currentIndex();
	if (index < 0 || index >= m_engines.size())
		return;

	bool compare = m_compare->isChecked() && m_engines.size() > 1;
	int index2 = m_engine2->currentIndex();
	if (compare && (index2 < 0 || index2 >= m_engines.size()))
		compare = false;

	QStringList fens;
	for (const Position& position : m_positions)
		fens.append(position.fen);
	fens.append(m_finalFen);

	m_points.clear();
	m_points.resize(fens.size());
	m_points2.clear();
	if (compare)
		m_points2.resize(fens.size());
	m_table->setRowCount(0);
	m_summary->clear();

	auto prepare = [this](int engineIndex, QString* program,
			      QStringList* arguments, QString* workDir) -> bool
	{
		const QPair<QString, QStringList> engine = m_engines.at(engineIndex);
		*program = engine.second.value(0);
		*arguments = engine.second.mid(1);
		if (program->isEmpty())
			return false;
		const QString dir = m_workDirs.value(engineIndex);
		if (!QFileInfo(*program).isAbsolute())
			*program = QDir(dir.isEmpty() ? QStringLiteral(".") : dir)
				.absoluteFilePath(*program);
		*workDir = dir.isEmpty() ? QFileInfo(*program).absolutePath() : dir;
		return true;
	};

	QString program;
	QStringList arguments;
	QString workDir;
	if (!prepare(index, &program, &arguments, &workDir))
	{
		m_status->setText(tr("That engine has no command configured."));
		return;
	}

	m_pending = compare ? 2 : 1;
	m_worker = new UciAnalysis(program, arguments, workDir,
		m_setups.value(index), fens, m_depth->value(), this);
	connect(m_worker, &UciAnalysis::point, this, &TridentAnalysisDialog::onPoint);
	connect(m_worker, &UciAnalysis::failed, this, &TridentAnalysisDialog::onFailed);
	connect(m_worker, &UciAnalysis::progress, this, [this](int done, int total)
	{
		m_progress->setMaximum(qMax(1, total));
		m_progress->setValue(done);
	});
	connect(m_worker, &UciAnalysis::finished, this, &TridentAnalysisDialog::maybeFinish);

	if (compare)
	{
		QString program2;
		QStringList arguments2;
		QString workDir2;
		if (!prepare(index2, &program2, &arguments2, &workDir2))
		{
			compare = false;
			m_pending = 1;
			m_points2.clear();
		}
		else
		{
			m_worker2 = new UciAnalysis(program2, arguments2, workDir2,
				m_setups.value(index2), fens, m_depth->value(), this);
			connect(m_worker2, &UciAnalysis::point,
				this, &TridentAnalysisDialog::onPoint2);
			connect(m_worker2, &UciAnalysis::failed,
				this, &TridentAnalysisDialog::onFailed);
			connect(m_worker2, &UciAnalysis::finished,
				this, &TridentAnalysisDialog::maybeFinish);
		}
	}

	m_analyze->setText(tr("Stop"));
	m_analyze->setEnabled(true);
	m_progress->setMaximum(fens.size());
	m_progress->setValue(0);
	m_status->setText(compare
		? tr("Comparing %1 positions with two engines at depth %2...")
			.arg(fens.size()).arg(m_depth->value())
		: tr("Analyzing %1 positions at depth %2...")
			.arg(fens.size()).arg(m_depth->value()));
	m_worker->start();
	if (m_worker2 != nullptr)
		m_worker2->start();
}

void TridentAnalysisDialog::onPoint(int index, double whiteCp, const QString& bestMove)
{
	if (index < 0 || index >= m_points.size())
		return;
	m_points[index].whiteCp = whiteCp;
	m_points[index].best = bestMove;
	m_points[index].valid = true;
}

void TridentAnalysisDialog::onPoint2(int index, double whiteCp, const QString& bestMove)
{
	if (index < 0 || index >= m_points2.size())
		return;
	m_points2[index].whiteCp = whiteCp;
	m_points2[index].best = bestMove;
	m_points2[index].valid = true;
}

void TridentAnalysisDialog::maybeFinish()
{
	if (m_pending > 0)
		--m_pending;
	if (m_pending > 0)
		return;

	if (m_worker != nullptr)
	{
		m_worker->deleteLater();
		m_worker = nullptr;
	}
	if (m_worker2 != nullptr)
	{
		m_worker2->deleteLater();
		m_worker2 = nullptr;
	}
	m_status->setText(tr("Analysis complete."));
	m_analyze->setText(tr("Analyze"));
	m_analyze->setEnabled(true);
	buildReport();
}

void TridentAnalysisDialog::onFailed(const QString& message)
{
	auto* failed = qobject_cast<UciAnalysis*>(sender());
	m_pending = 0;
	if (m_worker != nullptr && m_worker != failed)
	{
		m_worker->stop();
		m_worker->deleteLater();
	}
	if (m_worker2 != nullptr && m_worker2 != failed)
	{
		m_worker2->stop();
		m_worker2->deleteLater();
	}
	if (failed != nullptr)
		failed->deleteLater();
	m_worker = nullptr;
	m_worker2 = nullptr;
	m_status->setText(tr("Analysis failed: %1").arg(message));
	m_analyze->setText(tr("Analyze"));
	m_analyze->setEnabled(true);
	m_progress->setValue(0);
}

QString TridentAnalysisDialog::formatEval(double cp) const
{
	if (std::abs(cp) >= 9000.0)
		return cp > 0 ? QStringLiteral("+M") : QStringLiteral("-M");
	const double pawns = cp / 100.0;
	if (pawns > 0)
		return QStringLiteral("+%1").arg(pawns, 0, 'f', 2);
	return QString::number(pawns, 'f', 2);
}

QString TridentAnalysisDialog::sanFor(const QString& fen, const QString& uci) const
{
	if (uci.isEmpty())
		return QString();
	Chess::Board* board = Chess::BoardFactory::create(QStringLiteral("standard"));
	if (board == nullptr)
		return uci;
	if (!board->setFenString(fen))
	{
		delete board;
		return uci;
	}
	const Chess::Move move = board->moveFromString(uci);
	QString san = uci;
	if (!move.isNull() && board->isLegalMove(move))
		san = board->moveString(move, Chess::Board::StandardAlgebraic);
	delete board;
	return san;
}

void TridentAnalysisDialog::buildReport()
{
	m_report.clear();
	m_table->setRowCount(0);
	for (int i = 0; i < m_positions.size(); ++i)
	{
		if (i + 1 >= m_points.size() || !m_points.at(i).valid || !m_points.at(i + 1).valid)
			continue;
		const Position& position = m_positions.at(i);
		const double before = position.white
			? m_points.at(i).whiteCp : -m_points.at(i).whiteCp;
		const double after = position.white
			? m_points.at(i + 1).whiteCp : -m_points.at(i + 1).whiteCp;
		const double loss = qMax(0.0, before - after);
		const QString bestMove = m_points.at(i).best;
		const bool playedBest = !bestMove.isEmpty() && bestMove == position.uci;

		MoveReport report;
		report.index = i;
		report.moveNo = position.moveNo;
		report.white = position.white;
		report.san = position.san;
		report.bestSan = sanFor(position.fen, bestMove);
		report.eval = m_points.at(i).whiteCp;
		report.loss = loss;
		report.accuracy = moveAccuracy(before, after);
		report.klass = classify(loss, playedBest);
		m_report.append(report);

		const int row = m_table->rowCount();
		m_table->insertRow(row);
		QString move = position.white
			? QStringLiteral("%1. %2").arg(position.moveNo).arg(position.san)
			: QStringLiteral("%1... %2").arg(position.moveNo).arg(position.san);
		auto item = [](const QString& text)
		{
			auto it = new QTableWidgetItem(text);
			return it;
		};
		m_table->setItem(row, 0, item(QString::number(position.moveNo)));
		m_table->setItem(row, 1, item(move));
		m_table->setItem(row, 2, item(formatEval(report.eval)));
		m_table->setItem(row, 3, item(report.bestSan));
		auto classItem = item(report.klass);
		classItem->setForeground(classColor(report.klass));
		m_table->setItem(row, 4, classItem);
		m_table->setItem(row, 5, item(QStringLiteral("%1%")
			.arg(report.accuracy, 0, 'f', 1)));
	}

	// Eval graph, White's point of view, in pawns.
	m_plot->clearGraphs();
	QVector<double> xs;
	QVector<double> ys;
	for (int i = 0; i < m_points.size(); ++i)
	{
		if (!m_points.at(i).valid)
			continue;
		xs.append(i / 2.0 + 0.5);
		ys.append(qBound(-10.0, m_points.at(i).whiteCp / 100.0, 10.0));
	}
	if (!xs.isEmpty())
	{
		auto graph = m_plot->addGraph();
		graph->setName(m_engine->currentText());
		graph->setData(xs, ys);
		QPen pen(QColor(0x3d, 0x7e, 0xc4));
		pen.setWidth(2);
		graph->setPen(pen);
		graph->setBrush(QColor(0x3d, 0x7e, 0xc4, 40));
		auto zero = m_plot->addGraph();
		QPen zeroPen(QColor(0x88, 0x88, 0x88));
		zeroPen.setStyle(Qt::DashLine);
		zero->setPen(zeroPen);
		zero->setData(QVector<double>{ xs.first(), xs.last() }, QVector<double>{ 0.0, 0.0 });

		// Second engine, dashed, when the comparison is enabled.
		if (m_points2.size() == m_points.size())
		{
			QVector<double> xs2;
			QVector<double> ys2;
			for (int i = 0; i < m_points2.size(); ++i)
			{
				if (!m_points2.at(i).valid)
					continue;
				xs2.append(i / 2.0 + 0.5);
				ys2.append(qBound(-10.0, m_points2.at(i).whiteCp / 100.0, 10.0));
			}
			if (!xs2.isEmpty())
			{
				auto second = m_plot->addGraph();
				second->setName(m_engine2->currentText());
				second->setData(xs2, ys2);
				QPen secondPen(QColor(0xe0, 0x7a, 0x1f));
				secondPen.setWidth(2);
				secondPen.setStyle(Qt::DashLine);
				second->setPen(secondPen);
			}
		}
		m_plot->xAxis->setRange(xs.first(), qMax(xs.last(), xs.first() + 1.0));
		m_plot->yAxis->setRange(-10, 10);
	}
	m_compareHtml = compareNote();
	m_plot->replot();
	updateSummary();
}

QString TridentAnalysisDialog::compareNote() const
{
	if (m_points2.size() != m_points.size())
		return QString();
	int shared = 0;
	double sumGap = 0.0;
	int bigGaps = 0;
	QStringList examples;
	for (int i = 0; i < m_points.size(); ++i)
	{
		if (!m_points.at(i).valid || !m_points2.at(i).valid)
			continue;
		double a = m_points.at(i).whiteCp;
		double b = m_points2.at(i).whiteCp;
		if (std::abs(a) >= 9000.0)
			a = a > 0 ? 1000.0 : -1000.0;
		if (std::abs(b) >= 9000.0)
			b = b > 0 ? 1000.0 : -1000.0;
		const double gap = std::abs(a - b) / 100.0;
		++shared;
		sumGap += gap;
		if (gap >= 1.0)
		{
			++bigGaps;
			if (examples.size() < 6 && i < m_positions.size())
			{
				const Position& p = m_positions.at(i);
				QString label = p.white
					? QStringLiteral("%1. %2").arg(p.moveNo).arg(p.san)
					: QStringLiteral("%1... %2").arg(p.moveNo).arg(p.san);
				examples.append(QStringLiteral("%1 (%2)")
					.arg(label, QString::number(gap, 'f', 1)));
			}
		}
	}
	if (shared == 0)
		return QString();
	QString html = QStringLiteral("<span style=\"color:%1;\">%2</span>")
		.arg(palette().color(QPalette::PlaceholderText).name())
		.arg(tr("Comparison (%1 vs %2): average eval gap %3 pawns, "
			"%4 of %5 positions differ by 1.00+ pawns.")
			.arg(m_engine->currentText(), m_engine2->currentText())
			.arg(sumGap / shared, 0, 'f', 2)
			.arg(bigGaps).arg(shared));
	if (!examples.isEmpty())
		html += QStringLiteral("<br>") + tr("Biggest disagreements: ") + examples.join(
			QStringLiteral(", "));
	return html;
}

void TridentAnalysisDialog::updateSummary()
{
	if (m_report.isEmpty())
		return;
	auto forSide = [this](bool white)
	{
		double accuracySum = 0.0;
		int accuracyCount = 0;
		QMap<QString, int> counts;
		for (const MoveReport& report : m_report)
		{
			if (report.white != white)
				continue;
			accuracySum += report.accuracy;
			++accuracyCount;
			counts[report.klass] += 1;
		}
		return qMakePair(accuracyCount > 0 ? accuracySum / accuracyCount : 0.0, counts);
	};
	const auto white = forSide(true);
	const auto black = forSide(false);
	auto line = [](const QString& name, const QColor& color,
		       const QPair<double, QMap<QString, int>>& data)
	{
		QStringList parts;
		for (const QString& klass : { QStringLiteral("Best"), QStringLiteral("Excellent"),
					      QStringLiteral("Good"), QStringLiteral("Inaccuracy"),
					      QStringLiteral("Mistake"), QStringLiteral("Blunder") })
		{
			const int count = data.second.value(klass);
			if (count > 0)
				parts.append(QStringLiteral("%1 %2").arg(count).arg(klass));
		}
		return QStringLiteral("<span style=\"color:%1; font-weight:bold;\">%2: "
			"%3% accuracy</span> &nbsp; %4")
			.arg(color.name(), name)
			.arg(data.first, 0, 'f', 1)
			.arg(parts.join(QStringLiteral(" &middot; ")));
	};
	m_summary->setText(QStringLiteral("%1<br>%2<br><span style=\"color:%3;\">%4</span>%5")
		.arg(line(tr("White"), QColor(0x22, 0x22, 0x22), white),
		     line(tr("Black"), QColor(0x22, 0x22, 0x22), black),
		     palette().color(QPalette::PlaceholderText).name(),
		     m_title.toHtmlEscaped(),
		     m_compareHtml.isEmpty() ? QString()
				: QStringLiteral("<br>") + m_compareHtml));
}
