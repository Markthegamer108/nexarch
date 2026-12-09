// SPDX-License-Identifier: GPL-3.0-or-later
// Copyright (C) 2026 Mark Ivanovskyy

#ifndef TRIDENTANALYSIS_H
#define TRIDENTANALYSIS_H

#include <QDialog>
#include <QJsonObject>
#include <QStringList>
#include <QVector>

class ChessGame;
class QCheckBox;
class QComboBox;
class QCustomPlot;
class QLabel;
class QProgressBar;
class QPushButton;
class QSpinBox;
class QTableWidget;
class UciAnalysis;

/*!
 * \brief A chess.com-style game report: accuracy, move classes and an eval graph.
 */
class TridentAnalysisDialog : public QDialog
{
	Q_OBJECT

	public:
		explicit TridentAnalysisDialog(ChessGame* game, QWidget* parent = nullptr);
		~TridentAnalysisDialog() override;

	private slots:
		void loadPgn();
		void analyze();
		void onPoint(int index, double whiteCp, const QString& bestMove);
		void onPoint2(int index, double whiteCp, const QString& bestMove);
		void onFailed(const QString& message);
		void onCompareToggled(bool on);
		void buildReport();

	private:
		struct Position
		{
			QString fen;
			QString uci;
			QString san;
			bool white;
			int moveNo;
		};
		struct Point
		{
			double whiteCp = 0.0;
			QString best;
			bool valid = false;
		};
		struct MoveReport
		{
			int index = 0;
			int moveNo = 0;
			bool white = true;
			QString san;
			QString bestSan;
			double eval = 0.0;
			double loss = 0.0;
			double accuracy = 0.0;
			QString klass;
		};

		void stopWorkers();
		void maybeFinish();
		void useGame(ChessGame* game);
		bool usePgn(const QString& text);
		void clearReport();
		QString formatEval(double cp) const;
		QString sanFor(const QString& fen, const QString& uci) const;
		QString compareNote() const;
		void updateSummary();

		QComboBox* m_engine;
		QComboBox* m_engine2;
		QCheckBox* m_compare;
		QSpinBox* m_depth;
		QPushButton* m_analyze;
		QPushButton* m_load;
		QProgressBar* m_progress;
		QLabel* m_status;
		QLabel* m_summary;
		QTableWidget* m_table;
		QCustomPlot* m_plot;

		QVector<QPair<QString, QStringList>> m_engines;
		QVector<QStringList> m_setups;
		QVector<QString> m_workDirs;
		QVector<Position> m_positions;
		QString m_finalFen;
		QVector<Point> m_points;
		QVector<Point> m_points2;
		QVector<MoveReport> m_report;
		UciAnalysis* m_worker;
		UciAnalysis* m_worker2;
		int m_pending;
		QString m_title;
		QString m_compareHtml;
};

#endif // TRIDENTANALYSIS_H
