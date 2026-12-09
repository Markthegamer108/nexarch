// SPDX-License-Identifier: GPL-3.0-or-later
// Copyright (C) 2026 Mark Ivanovskyy

#include "tridentuci.h"

#include <QTimer>

#include <cmath>

namespace
{
constexpr double MateScore = 10000.0;

QString fenField(const QString& fen, int index)
{
	const QStringList parts = fen.split(QLatin1Char(' '));
	return index < parts.size() ? parts.at(index) : QString();
}

bool fenWhiteToMove(const QString& fen)
{
	return fenField(fen, 1) != QLatin1String("b");
}
}

UciAnalysis::UciAnalysis(const QString& program, const QStringList& arguments,
			 const QString& workDir, const QStringList& setup,
			 const QStringList& fens, int depth, QObject* parent)
	: QObject(parent),
	  m_process(new QProcess(this)),
	  m_setup(setup),
	  m_fens(fens),
	  m_depth(depth),
	  m_index(0),
	  m_state(0),
	  m_score(0.0),
	  m_hasScore(false),
	  m_timeout(new QTimer(this))
{
	m_process->setProgram(program);
	m_process->setArguments(arguments);
	if (!workDir.isEmpty())
		m_process->setWorkingDirectory(workDir);
	m_process->setProcessChannelMode(QProcess::SeparateChannels);

	m_timeout->setSingleShot(true);
	m_timeout->setInterval(45000);
	connect(m_timeout, &QTimer::timeout, this, &UciAnalysis::onTimeout);
	connect(m_process, &QProcess::started, this, &UciAnalysis::onStarted);
	connect(m_process, &QProcess::readyReadStandardOutput,
		this, &UciAnalysis::onReadyRead);
	connect(m_process, &QProcess::errorOccurred, this, &UciAnalysis::onError);
}

void UciAnalysis::start()
{
	if (m_fens.isEmpty())
	{
		emit failed(tr("There is nothing to analyze."));
		return;
	}
	m_process->start();
	if (!m_process->waitForStarted(5000))
	{
		finishWithError(tr("Could not start the engine: %1")
			.arg(m_process->errorString()));
		return;
	}
	m_timeout->start();
}

void UciAnalysis::stop()
{
	m_state = 3;
	m_timeout->stop();
	if (m_process->state() != QProcess::NotRunning)
	{
		m_process->write("quit\n");
		m_process->waitForFinished(1000);
		if (m_process->state() != QProcess::NotRunning)
			m_process->kill();
	}
}

void UciAnalysis::onStarted()
{
	m_process->write("uci\n");
}

void UciAnalysis::onReadyRead()
{
	m_buffer += QString::fromUtf8(m_process->readAllStandardOutput());
	int newline;
	while ((newline = m_buffer.indexOf(QLatin1Char('\n'))) >= 0)
	{
		const QString line = m_buffer.left(newline).trimmed();
		m_buffer.remove(0, newline + 1);
		parseLine(line);
	}
}

void UciAnalysis::onError(QProcess::ProcessError error)
{
	if (error == QProcess::FailedToStart)
		finishWithError(tr("The engine could not be started."));
}

void UciAnalysis::onTimeout()
{
	if (m_state != 3)
		finishWithError(tr("The engine did not answer in time."));
}

void UciAnalysis::sendNext()
{
	if (m_index >= m_fens.size())
	{
		m_state = 3;
		m_timeout->stop();
		m_process->write("quit\n");
		emit finished();
		return;
	}
	m_state = 2;
	m_hasScore = false;
	m_best.clear();
	m_process->write(QStringLiteral("position fen %1\ngo depth %2\n")
		.arg(m_fens.at(m_index)).arg(m_depth).toUtf8());
	m_timeout->start();
}

void UciAnalysis::parseLine(const QString& line)
{
	if (m_state == 0)
	{
		if (line == QLatin1String("uciok"))
		{
			for (const QString& option : m_setup)
				m_process->write((option + QLatin1Char('\n')).toUtf8());
			m_process->write("isready\n");
			m_state = 1;
		}
		return;
	}
	if (m_state == 1)
	{
		if (line == QLatin1String("readyok"))
			sendNext();
		return;
	}
	if (m_state != 2)
		return;

	if (line.startsWith(QLatin1String("info ")))
	{
		const QStringList tokens = line.split(QLatin1Char(' '), Qt::SkipEmptyParts);
		for (int i = 0; i < tokens.size(); ++i)
		{
			if (tokens.at(i) == QLatin1String("score") && i + 2 < tokens.size())
			{
				const QString kind = tokens.at(i + 1);
				const double value = tokens.at(i + 2).toDouble();
				if (kind == QLatin1String("cp"))
				{
					m_score = value;
					m_hasScore = true;
				}
				else if (kind == QLatin1String("mate"))
				{
					const double magnitude = MateScore
						- qMin(std::abs(value), 90.0) * 10.0;
					m_score = value >= 0 ? magnitude : -magnitude;
					m_hasScore = true;
				}
			}
			if (tokens.at(i) == QLatin1String("pv") && i + 1 < tokens.size())
				m_best = tokens.at(i + 1);
		}
		return;
	}
	if (line.startsWith(QLatin1String("bestmove")))
	{
		const QStringList tokens = line.split(QLatin1Char(' '), Qt::SkipEmptyParts);
		QString best = tokens.size() > 1 ? tokens.at(1) : QString();
		if (best == QLatin1String("(none)"))
			best.clear();
		if (best.isEmpty() && !m_best.isEmpty())
			best = m_best;
		const bool white = m_index < m_fens.size()
			? fenWhiteToMove(m_fens.at(m_index)) : true;
		const double whiteCp = m_hasScore ? (white ? m_score : -m_score) : 0.0;
		emit point(m_index, whiteCp, best);
		++m_index;
		emit progress(m_index, m_fens.size());
		sendNext();
	}
}

void UciAnalysis::finishWithError(const QString& message)
{
	if (m_state == 3)
		return;
	m_state = 3;
	m_timeout->stop();
	if (m_process->state() != QProcess::NotRunning)
		m_process->kill();
	emit failed(message);
}
