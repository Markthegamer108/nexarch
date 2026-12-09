// SPDX-License-Identifier: GPL-3.0-or-later
// Copyright (C) 2026 Mark Ivanovskyy

#ifndef TRIDENTUCI_H
#define TRIDENTUCI_H

#include <QObject>
#include <QProcess>
#include <QStringList>

class QTimer;

/*!
 * \brief Runs a UCI engine over a list of positions, one after another.
 *
 * Emits one point per position: the score in centipawns from White's
 * point of view and the engine's best move. This is deliberately a thin,
 * synchronous-per-position client so the result for a move is always
 * comparable with the result for the position after it.
 */
class UciAnalysis : public QObject
{
	Q_OBJECT

	public:
		UciAnalysis(const QString& program, const QStringList& arguments,
			    const QString& workDir, const QStringList& setup,
			    const QStringList& fens, int depth,
			    QObject* parent = nullptr);
		void start();
		void stop();

	signals:
		void progress(int done, int total);
		void point(int index, double whiteCp, const QString& bestMove);
		void failed(const QString& message);
		void finished();

	private slots:
		void onStarted();
		void onReadyRead();
		void onError(QProcess::ProcessError error);
		void onTimeout();

	private:
		void sendNext();
		void parseLine(const QString& line);
		void finishWithError(const QString& message);

		QProcess* m_process;
		QStringList m_setup;
		QStringList m_fens;
		int m_depth;
		int m_index;
		int m_state;
		QString m_buffer;
		QString m_best;
		double m_score;
		bool m_hasScore;
		QTimer* m_timeout;
};

#endif // TRIDENTUCI_H
