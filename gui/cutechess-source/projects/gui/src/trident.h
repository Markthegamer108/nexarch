// SPDX-License-Identifier: GPL-3.0-or-later
// Copyright (C) 2026 Mark Ivanovskyy

#ifndef TRIDENT_H
#define TRIDENT_H

// Single source of truth for the project's public repository. The GitHub repo
// is still named "nexarch"; flip this in one place to ".../trident" once the
// repo is renamed (planned for the release that beats Stockfish at bullet,
// blitz and classical).
#define TRIDENT_REPO_URL "https://github.com/Markthegamer108/nexarch"

// Fixed online arena server. Shown read-only in the UI; deliberately not
// user-editable (the project runs exactly one online server).
#define TRIDENT_ARENA_URL "https://cutechess.duckdns.org"

#include <QDialog>
#include <QImage>
#include <QJsonArray>
#include <QJsonObject>
#include <QLabel>
#include <QNetworkAccessManager>
#include <QNetworkRequest>
#include <QStringList>
#include <QTimer>
#include <chessplayer.h>
#include <humanplayer.h>
#include <playerbuilder.h>

class QCheckBox;
class QComboBox;
class QLineEdit;
class QListWidget;
class QMouseEvent;
class QPushButton;
class QNetworkReply;
class QSlider;
class QTableWidget;
class QTextBrowser;

class RemotePlayer : public ChessPlayer
{
	Q_OBJECT

	public:
		explicit RemotePlayer(QObject* parent = nullptr);
		virtual void endGame(const Chess::Result& result);
		virtual void makeMove(const Chess::Move& move);
		virtual bool supportsVariant(const QString& variant) const;
		virtual bool isHuman() const;

	public slots:
		void receiveMove(const QString& uci);
		void receiveMoves(const QStringList& moves);

	protected:
		virtual void startGame();
		virtual void startThinking();

	private:
		Chess::Move m_buffer;
};

class RemoteBuilder : public PlayerBuilder
{
	public:
		explicit RemoteBuilder(const QString& name);
		virtual bool isHuman() const;
		virtual ChessPlayer* create(QObject* receiver,
					    const char* method,
					    QObject* parent,
					    QString* error) const;
};

/*!
 * A human player whose moves are sent to the arena instead of being applied
 * locally. Used in team games, where the server (which also receives moves
 * from the teammate) is the single source of truth.
 */
class RelayHuman : public HumanPlayer
{
	Q_OBJECT

	public:
		explicit RelayHuman(QObject* parent = nullptr);
		virtual void makeMove(const Chess::Move& move);

	public slots:
		/*! Board input in a team game: report the move, don't apply it locally. */
		void onHumanMove(const Chess::GenericMove& move, const Chess::Side& side);

	signals:
		void moveToServer(const QString& uci);
};

class RelayBuilder : public PlayerBuilder
{
	public:
		explicit RelayBuilder(const QString& name);
		virtual bool isHuman() const;
		virtual ChessPlayer* create(QObject* receiver,
					    const char* method,
					    QObject* parent,
					    QString* error) const;
};

class TridentOnline : public QObject
{
	Q_OBJECT

	public:
		explicit TridentOnline(QObject* parent = nullptr);
		void setAccount(const QString& name, const QString& token);
		void quickMatch(const QString& server, const QString& tc);
		void createRoom(const QString& server, const QString& tc,
				const QString& mode = QStringLiteral("1v1"));
		void joinRoom(const QString& server, const QString& room);
		void resumeGame(const QString& server, const QString& room);
		void findMyGames(const QString& server);
		void startPolling();
		void stopPolling();
		void cancelMatch();
		QString server() const;
		QString room() const;
		QString token() const;
		QString color() const;
		QString playerName() const;
		QString opponentName() const;
		QStringList initialMoves() const;
		int initialCount() const;
		QString tc() const;
		bool isTeam() const;
		bool isQueued() const;
		int clockBase() const;
		int clockInc() const;
		int clockMoves() const;
		int clockLeft(bool white) const;

	public slots:
		void sendMove(const QString& uci);
		void reportResult(const QString& result);
		void sendChat(const QString& text);
		void setDrawAction(const QString& action);
		void resignGame();
		void abortGame();
		void sendReport(const QString& reason);

	signals:
		void ready();
		void matched();
		void queued();
		void started();
		void failed(const QString& message);
		void status(const QString& text);
		void movesReceived(const QStringList& moves);
		void stateChanged(const QJsonObject& state);
		void gameOver(const QString& result);
		void actionDone(const QString& action);
		void myGames(const QJsonArray& games);

	private slots:
		void poll();
		void pollQueue();
		void handleRoom();
		void handleMove();
		void handleState();
		void handleQueue();
		void handleResume();
		void handleMyGames();
		void handleAction();
		void abortPoll();

	private:
		void post(const QString& path, const QJsonObject& body, const char* slot);
		void applyState(const QJsonObject& state, bool initial);
		QString base() const;
		QNetworkRequest request(const QString& path) const;

		QNetworkAccessManager m_net;
		QTimer m_timer;
		QTimer m_queueTimer;
		QNetworkReply* m_pending;
		QString m_server;
		QString m_room;
		QString m_token;
		QString m_accountToken;
		QString m_color;
		QString m_name;
		QString m_opponent;
		QString m_tc;
		QString m_mode;
		QStringList m_initialMoves;
		int m_count;
		int m_clockBase;
		int m_clockInc;
		int m_clockMoves;
		int m_clockW;
		int m_clockB;
		bool m_polling;
		bool m_queuePolling;
		bool m_started;
		bool m_inFlight;
};

class TridentAvatar : public QLabel
{
	Q_OBJECT

	public:
		explicit TridentAvatar(QWidget* parent = nullptr);
		void setUser(const QString& name, qint64 updated = 0, int size = 64);
		void setPicture(const QImage& image);

	signals:
		void clicked();

	protected:
		virtual void mousePressEvent(QMouseEvent* event);

	private:
		void reload();
		void render();

		QNetworkAccessManager m_net;
		QImage m_image;
		QString m_name;
		int m_size;
		qint64 m_updated;
};

class TridentLoginDialog : public QDialog
{
	Q_OBJECT

	public:
		explicit TridentLoginDialog(QWidget* parent = nullptr);
		bool loggedIn() const;

	private slots:
		void login();
		void createAccount();
		void handleReply();

	private:
		void submit(bool create);

		QNetworkAccessManager m_net;
		QLineEdit* m_name;
		QLineEdit* m_password;
		QLabel* m_status;
		QPushButton* m_login;
		QPushButton* m_create;
		bool m_loggedIn;
};

class TridentProfileDialog : public QDialog
{
	Q_OBJECT

	public:
		explicit TridentProfileDialog(QWidget* parent = nullptr);

	private slots:
		void uploadAvatar();
		void loadMe();
		void handleAvatar();
		void handleMe();

	private:
		QNetworkAccessManager m_net;
		TridentAvatar* m_avatar;
		QLabel* m_name;
		QLabel* m_ratings;
		QLabel* m_status;
		QPushButton* m_upload;
		QPushButton* m_logout;
};

class TridentOnlineDialog : public QDialog
{
	Q_OBJECT

	public:
		explicit TridentOnlineDialog(QWidget* parent = nullptr);
		TridentOnline* takeOnline();
		QString color() const;
		QStringList initialMoves() const;
		int initialCount() const;
		bool isTeam() const;

	private slots:
		void quickMatch();
		void createRoom();
		void joinRoom();
		void resumeClicked();
		void openProfile();
		void onMyGames(const QJsonArray& games);
		void onReady();
		void onMatched();
		void onStarted();
		void onState(const QJsonObject& state);
		void onFailed(const QString& message);
		void updateMode();

	private:
		TridentOnline* m_online;
		TridentAvatar* m_avatar;
		QLabel* m_account;
		QComboBox* m_mode;
		QComboBox* m_tc;
		QLineEdit* m_server;
		QLineEdit* m_room;
		QLabel* m_status;
		QLabel* m_code;
		QListWidget* m_seats;
		QPushButton* m_quick;
		QPushButton* m_create;
		QPushButton* m_join;
		QPushButton* m_resume;
		QPushButton* m_profile;
		QString m_resumeRoom;
		QString m_chosenColor;
		bool m_chosenTeam;
};

class TridentGamePanel : public QWidget
{
	Q_OBJECT

	public:
		explicit TridentGamePanel(TridentOnline* online, QWidget* parent = nullptr);
		QString room() const;

	private slots:
		void onState(const QJsonObject& state);
		void onGameOver(const QString& result);
		void sendChat();
		void drawClicked();
		void resignClicked();
		void abortClicked();
		void reportClicked();
		void pollChat();
		void chatReply();
		void tickClocks();

	private:
		QNetworkRequest request(const QString& path) const;
		QString server() const;
		void addSystem(const QString& text);
		void addMessage(const QString& name, const QString& text);
		void updateButtons();

		TridentOnline* m_online;
		QNetworkAccessManager m_net;
		QTimer m_chatTimer;
		QTimer m_tickTimer;
		QTextBrowser* m_chat;
		QLineEdit* m_input;
		QPushButton* m_send;
		QPushButton* m_draw;
		QPushButton* m_resign;
		QPushButton* m_abort;
		QPushButton* m_report;
		QLabel* m_whiteName;
		QLabel* m_blackName;
		QLabel* m_whiteClock;
		QLabel* m_blackClock;
		QLabel* m_status;
		qint64 m_lastChat;
		int m_moves;
		double m_clockW;
		double m_clockB;
		QString m_turn;
		qint64 m_stateAt;
		QString m_offer;
		QString m_offerPrompted;
		QString m_ourColor;
		bool m_finished;
};

class TridentRankingsDialog : public QDialog
{
	Q_OBJECT

	public:
		explicit TridentRankingsDialog(QWidget* parent = nullptr);

	private slots:
		void loadArena();
		void arenaReply();

	private:
		QNetworkAccessManager m_net;
		QComboBox* m_tc;
		QTableWidget* m_table;
		QLabel* m_status;
};

class TridentSettingsDialog : public QDialog
{
	Q_OBJECT

	public:
		explicit TridentSettingsDialog(QWidget* parent = nullptr);

	private slots:
		void save();

	private:
		QCheckBox* m_telemetry;
		QSlider* m_strength;
		QLabel* m_strengthLabel;
};

class TridentCreditsDialog : public QDialog
{
	Q_OBJECT

	public:
		explicit TridentCreditsDialog(QWidget* parent = nullptr);
};

namespace Trident
{
	QString telemetryUrl();
	bool telemetryEnabled();
	void setTelemetryEnabled(bool enabled);
	QString sessionToken();
	QString sessionName();
	bool loggedIn();
	void setSession(const QString& token, const QString& name);
	void clearSession();
	int strength();
	void setStrength(int elo);
	void applyStrength();
	void sendGame(const QString& pgn, const QString& result);
}

#endif
