/*
    This file is part of Cute Chess.
    Copyright (C) 2008-2018 Cute Chess authors

    Cute Chess is free software: you can redistribute it and/or modify
    it under the terms of the GNU General Public License as published by
    the Free Software Foundation, either version 3 of the License, or
    (at your option) any later version.

    Cute Chess is distributed in the hope that it will be useful,
    but WITHOUT ANY WARRANTY; without even the implied warranty of
    MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
    GNU General Public License for more details.

    You should have received a copy of the GNU General Public License
    along with Cute Chess.  If not, see <http://www.gnu.org/licenses/>.
*/

#include "cutechessapp.h"

#include <QCoreApplication>
#include <QDir>
#include <QTime>
#include <QFileInfo>
#include <QSettings>
#include <QPalette>
#include <QStyleFactory>
#include <QFile>
#include <QFileSystemWatcher>
#include <QJsonDocument>
#include <QJsonParseError>

#include <mersenne.h>
#include <enginemanager.h>
#include <gamemanager.h>
#include <board/boardfactory.h>
#include <chessgame.h>
#include <timecontrol.h>
#include <humanbuilder.h>

#include "mainwindow.h"
#include "settingsdlg.h"
#include "tournamentresultsdlg.h"
#include "gamedatabasedlg.h"
#include "gamedatabasemanager.h"
#include "importprogressdlg.h"
#include "pgnimporter.h"
#include "gamewall.h"
#ifndef Q_OS_WIN32
#	include <sys/types.h>
#	include <pwd.h>
#endif


CuteChessApplication::CuteChessApplication(int& argc, char* argv[])
	: QApplication(argc, argv),
	  m_settingsDialog(nullptr),
	  m_tournamentResultsDialog(nullptr),
	  m_engineManager(nullptr),
	  m_engineWatcher(nullptr),
	  m_gameManager(nullptr),
	  m_gameDatabaseManager(nullptr),
	  m_gameDatabaseDialog(nullptr),
	  m_gameWall(nullptr),
	  m_initialWindowCreated(false)
{
	Mersenne::initialize(QTime(0,0,0).msecsTo(QTime::currentTime()));

	if (palette().color(QPalette::Window).lightness() < 128)
	{
		setStyle(QStyleFactory::create("Fusion"));
		QPalette light;
		light.setColor(QPalette::Window, QColor(239, 239, 239));
		light.setColor(QPalette::WindowText, Qt::black);
		light.setColor(QPalette::Base, Qt::white);
		light.setColor(QPalette::AlternateBase, QColor(246, 246, 246));
		light.setColor(QPalette::ToolTipBase, Qt::white);
		light.setColor(QPalette::ToolTipText, Qt::black);
		light.setColor(QPalette::Text, Qt::black);
		light.setColor(QPalette::Button, QColor(239, 239, 239));
		light.setColor(QPalette::ButtonText, Qt::black);
		light.setColor(QPalette::BrightText, Qt::red);
		light.setColor(QPalette::Link, QColor(0, 102, 204));
		light.setColor(QPalette::Highlight, QColor(48, 140, 198));
		light.setColor(QPalette::HighlightedText, Qt::white);
		light.setColor(QPalette::Disabled, QPalette::Text, QColor(120, 120, 120));
		light.setColor(QPalette::Disabled, QPalette::ButtonText, QColor(120, 120, 120));
		light.setColor(QPalette::Disabled, QPalette::WindowText, QColor(120, 120, 120));
		setPalette(light);
	}

	// Set the application icon
	QIcon icon;
	icon.addFile(":/icons/cutechess_512x512.png");
	icon.addFile(":/icons/cutechess_256x256.png");
	icon.addFile(":/icons/cutechess_128x128.png");
	icon.addFile(":/icons/cutechess_64x64.png");
	icon.addFile(":/icons/cutechess_32x32.png");
	icon.addFile(":/icons/cutechess_24x24.png");
	icon.addFile(":/icons/cutechess_16x16.png");
	setWindowIcon(icon);

	setQuitOnLastWindowClosed(false);

	QCoreApplication::setOrganizationName("cutechess");
	QCoreApplication::setOrganizationDomain("cutechess.com");
	QCoreApplication::setApplicationName("cutechess");
	QApplication::setApplicationDisplayName("Cute Chess - Trident Remake");
	QCoreApplication::setApplicationVersion(CUTECHESS_VERSION);

	// Use Ini format on all platforms
	QSettings::setDefaultFormat(QSettings::IniFormat);

	// Load the engines
	engineManager()->loadEngines(configPath() + QLatin1String("/engines.json"));

	// Live-reload engines whenever engines.json changes on disk (drag-and-drop
	// installs, catalog downloads, external edits) so no restart is needed.
	const QString enginesFile = configPath() + QLatin1String("/engines.json");
	m_engineWatcher = new QFileSystemWatcher(this);
	m_engineWatcher->addPath(enginesFile);
	m_engineWatcher->addPath(configPath());
	connect(m_engineWatcher, &QFileSystemWatcher::fileChanged,
		this, &CuteChessApplication::reloadEngines);
	connect(m_engineWatcher, &QFileSystemWatcher::directoryChanged,
		this, &CuteChessApplication::reloadEngines);

	// Read the game database state
	gameDatabaseManager()->readState(configPath() + QLatin1String("/gamedb.bin"));

	connect(this, SIGNAL(lastWindowClosed()), this, SLOT(onLastWindowClosed()));
	connect(this, SIGNAL(aboutToQuit()), this, SLOT(onAboutToQuit()));
}

CuteChessApplication::~CuteChessApplication()
{
	delete m_gameDatabaseDialog;
	delete m_settingsDialog;
	delete m_tournamentResultsDialog;
	delete m_gameWall;
}

CuteChessApplication* CuteChessApplication::instance()
{
	return static_cast<CuteChessApplication*>(QApplication::instance());
}

QString CuteChessApplication::userName()
{
	#ifdef Q_OS_WIN32
	return qgetenv("USERNAME");
	#else
	if (QSettings().value("ui/use_full_user_name", true).toBool())
	{
		auto pwd = getpwnam(qgetenv("USER"));
		if (pwd != nullptr)
			return QString(pwd->pw_gecos).split(',')[0];
	}
	return qgetenv("USER");
	#endif
}

QString CuteChessApplication::configPath()
{
	// We want to have the exact same config path in "gui" and
	// "cli" applications so that they can share resources
	QSettings settings;
	QFileInfo fi(settings.fileName());
	QDir dir(fi.absolutePath());

	if (!dir.exists())
		dir.mkpath(fi.absolutePath());

	return fi.absolutePath();
}

void CuteChessApplication::reloadEngines()
{
	const QString path = configPath() + QLatin1String("/engines.json");
	if (!QFile::exists(path))
		return;

	// Only swap the live list after the file is a complete JSON array. This
	// ignores the partial writes that some editors/savers produce, which would
	// otherwise leave the engine list empty.
	QFile file(path);
	if (!file.open(QIODevice::ReadOnly))
		return;
	QJsonParseError error;
	const QJsonDocument doc = QJsonDocument::fromJson(file.readAll(), &error);
	file.close();
	if (error.error != QJsonParseError::NoError || !doc.isArray())
	{
		if (!m_engineWatcher->files().contains(path))
			m_engineWatcher->addPath(path);
		return;
	}

	EngineManager* manager = engineManager();
	manager->setEngines(QList<EngineConfiguration>());
	manager->loadEngines(path);

	// A rename-style save makes the watcher drop the file; re-arm it.
	if (!m_engineWatcher->files().contains(path))
		m_engineWatcher->addPath(path);

	emit enginesReloaded();
	qWarning("Engines reloaded from %s: %d engine(s)",
	      qUtf8Printable(path), manager->engineCount());
}

EngineManager* CuteChessApplication::engineManager()
{
	if (m_engineManager == nullptr)
		m_engineManager = new EngineManager(this);

	return m_engineManager;
}

GameManager* CuteChessApplication::gameManager()
{
	if (m_gameManager == nullptr)
	{
		m_gameManager = new GameManager(this);
		int concurrency = QSettings()
			.value("tournament/concurrency", 1).toInt();
		m_gameManager->setConcurrency(concurrency);
	}

	return m_gameManager;
}

QList<MainWindow*> CuteChessApplication::gameWindows()
{
	m_gameWindows.removeAll(nullptr);

	QList<MainWindow*> gameWindowList;
	const auto gameWindows = m_gameWindows;
	for (const auto& window : gameWindows)
		gameWindowList << window.data();

	return gameWindowList;
}

MainWindow* CuteChessApplication::newGameWindow(ChessGame* game)
{
	MainWindow* mainWindow = new MainWindow(game);
	m_gameWindows.prepend(mainWindow);
	mainWindow->show();
	m_initialWindowCreated = true;

	return mainWindow;
}

void CuteChessApplication::newDefaultGame()
{
	// default game is a human versus human game using standard variant and
	// infinite time control
	ChessGame* game = new ChessGame(Chess::BoardFactory::create("standard"),
		new PgnGame());

	game->setTimeControl(TimeControl("inf"));
	game->pause();

	connect(game, SIGNAL(started(ChessGame*)),
		this, SLOT(newGameWindow(ChessGame*)));

	gameManager()->newGame(game,
			       new HumanBuilder(userName()),
			       new HumanBuilder(userName()));
}

void CuteChessApplication::showGameWindow(int index)
{
	auto gameWindow = m_gameWindows.at(index);
	gameWindow->activateWindow();
	gameWindow->raise();
}

GameDatabaseManager* CuteChessApplication::gameDatabaseManager()
{
	if (m_gameDatabaseManager == nullptr)
		m_gameDatabaseManager = new GameDatabaseManager(this);

	return m_gameDatabaseManager;
}

void CuteChessApplication::showSettingsDialog()
{
	if (m_settingsDialog == nullptr)
		m_settingsDialog = new SettingsDialog();

	showDialog(m_settingsDialog);
}

void CuteChessApplication::showTournamentResultsDialog()
{
	showDialog(tournamentResultsDialog());
}

TournamentResultsDialog*CuteChessApplication::tournamentResultsDialog()
{
	if (m_tournamentResultsDialog == nullptr)
		m_tournamentResultsDialog = new TournamentResultsDialog();

	return m_tournamentResultsDialog;
}

void CuteChessApplication::showGameDatabaseDialog()
{
	if (m_gameDatabaseDialog == nullptr)
		m_gameDatabaseDialog = new GameDatabaseDialog(gameDatabaseManager());

	showDialog(m_gameDatabaseDialog);
}

void CuteChessApplication::showGameWall()
{
	if (m_gameWall == nullptr)
	{
		m_gameWall = new GameWall(gameManager());
		auto flags = m_gameWall->windowFlags();
		m_gameWall->setWindowFlags(flags | Qt::Window);
		m_gameWall->setAttribute(Qt::WA_DeleteOnClose, true);
		m_gameWall->setWindowTitle(tr("Active Games"));
	}

	showDialog(m_gameWall);
}

void CuteChessApplication::onQuitAction()
{
	closeDialogs();
	closeAllWindows();
}

void CuteChessApplication::onLastWindowClosed()
{
	if (!m_initialWindowCreated)
		return;

	if (m_gameManager != nullptr)
	{
		connect(m_gameManager, SIGNAL(finished()), this, SLOT(quit()));
		m_gameManager->finish();
	}
	else
		quit();
}

void CuteChessApplication::onAboutToQuit()
{
	if (gameDatabaseManager()->isModified())
		gameDatabaseManager()->writeState(configPath() + QLatin1String("/gamedb.bin"));
}

void CuteChessApplication::showDialog(QWidget* dlg)
{
	Q_ASSERT(dlg != nullptr);

	if (dlg->isMinimized())
		dlg->showNormal();
	else
		dlg->show();

	dlg->raise();
	dlg->activateWindow();
}

void CuteChessApplication::closeDialogs()
{
	if (m_tournamentResultsDialog)
		m_tournamentResultsDialog->close();
	if (m_gameDatabaseDialog)
		m_gameDatabaseDialog->close();
	if (m_settingsDialog)
		m_settingsDialog->close();
	if (m_gameWall)
		m_gameWall->close();
}
