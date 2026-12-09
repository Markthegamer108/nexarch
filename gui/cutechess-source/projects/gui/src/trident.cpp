// SPDX-License-Identifier: GPL-3.0-or-later
// Copyright (C) 2026 Mark Ivanovskyy

#include "trident.h"

#include <QCheckBox>
#include <QComboBox>
#include <QCoreApplication>
#include <QDateTime>
#include <QDialogButtonBox>
#include <QFile>
#include <QFileDialog>
#include <QFormLayout>
#include <QGroupBox>
#include <QHBoxLayout>
#include <QGridLayout>
#include <QHeaderView>
#include <QInputDialog>
#include <QJsonArray>
#include <QJsonDocument>
#include <QLabel>
#include <QLineEdit>
#include <QListWidget>
#include <QMessageBox>
#include <QMouseEvent>
#include <QNetworkReply>
#include <QNetworkRequest>
#include <QPainter>
#include <QPainterPath>
#include <QPushButton>
#include <QRandomGenerator>
#include <QSettings>
#include <QSlider>
#include <QTableWidget>
#include <QTextBrowser>
#include <QTextStream>
#include <QUrlQuery>
#include <QUuid>
#include <QVBoxLayout>

#include <board/board.h>
#include <board/boardfactory.h>
#include <board/move.h>
#include <board/piece.h>
#include <board/westernboard.h>
#include <board/result.h>
#include <pgngame.h>
#include <engineconfiguration.h>
#include <enginemanager.h>
#include "cutechessapp.h"


namespace
{
QString uciFromGeneric(const Chess::GenericMove& move)
{
	if (move.isNull())
		return QString();
	QChar file = QChar('a' + move.sourceSquare().file());
	QChar rank = QChar('1' + move.sourceSquare().rank());
	QString uci = QString() + file + rank;
	file = QChar('a' + move.targetSquare().file());
	rank = QChar('1' + move.targetSquare().rank());
	uci += QString() + file + rank;
	if (move.promotion() > 0)
	{
		QChar piece('q');
		switch (move.promotion())
		{
		case Chess::WesternBoard::Knight: piece = 'n'; break;
		case Chess::WesternBoard::Bishop: piece = 'b'; break;
		case Chess::WesternBoard::Rook: piece = 'r'; break;
		default: break;
		}
		uci += piece;
	}
	return uci;
}

QJsonObject replyJson(QNetworkReply* reply)
{
	QByteArray data = reply->readAll();
	QJsonParseError error;
	QJsonDocument doc = QJsonDocument::fromJson(data, &error);
	if (error.error != QJsonParseError::NoError || !doc.isObject())
		return QJsonObject();
	return doc.object();
}

QString errorText(QNetworkReply* reply, const QJsonObject& obj)
{
	if (obj.contains("error"))
		return obj.value("error").toString();
	if (reply->error() != QNetworkReply::NoError)
		return reply->errorString();
	return QString();
}

QString formatClock(double seconds)
{
	int total = int(seconds + 0.5);
	if (total < 0)
		total = 0;
	if (total >= 3600)
		return QString("%1:%2:%3").arg(total / 3600)
			.arg((total / 60) % 60, 2, 10, QChar('0'))
			.arg(total % 60, 2, 10, QChar('0'));
	return QString("%1:%2").arg(total / 60)
		.arg(total % 60, 2, 10, QChar('0'));
}
}

RemotePlayer::RemotePlayer(QObject* parent)
	: ChessPlayer(parent)
{
	setState(Idle);
	setName("Opponent");
}

void RemotePlayer::startGame()
{
	m_buffer = Chess::Move();
}

void RemotePlayer::startThinking()
{
	if (m_buffer.isNull())
		return;
	Chess::Move move = m_buffer;
	m_buffer = Chess::Move();
	if (board() != nullptr && board()->isLegalMove(move))
		emitMove(move);
}

void RemotePlayer::endGame(const Chess::Result& result)
{
	m_buffer = Chess::Move();
	ChessPlayer::endGame(result);
	setState(Idle);
}

void RemotePlayer::makeMove(const Chess::Move& move)
{
	Q_UNUSED(move);
}

bool RemotePlayer::supportsVariant(const QString& variant) const
{
	Q_UNUSED(variant);
	return true;
}

bool RemotePlayer::isHuman() const
{
	return false;
}

void RemotePlayer::receiveMove(const QString& uci)
{
	if (board() == nullptr || uci.isEmpty())
		return;
	if (state() != Thinking && state() != Observing)
		return;
	Chess::Move move = board()->moveFromString(uci);
	if (move.isNull() || !board()->isLegalMove(move))
		return;
	if (board()->sideToMove() != side())
		return;
	if (state() != Thinking)
	{
		m_buffer = move;
		return;
	}
	emitMove(move);
}

void RemotePlayer::receiveMoves(const QStringList& moves)
{
	for (const QString& move : moves)
		receiveMove(move);
}

RemoteBuilder::RemoteBuilder(const QString& name)
	: PlayerBuilder(name)
{
}

bool RemoteBuilder::isHuman() const
{
	return false;
}

ChessPlayer* RemoteBuilder::create(QObject* receiver,
				   const char* method,
				   QObject* parent,
				   QString* error) const
{
	Q_UNUSED(receiver);
	Q_UNUSED(method);
	Q_UNUSED(error);
	auto player = new RemotePlayer(parent);
	player->setName(name());
	return player;
}

RelayHuman::RelayHuman(QObject* parent)
	: HumanPlayer(parent)
{
}

void RelayHuman::makeMove(const Chess::Move& move)
{
	// Team games are server-authoritative: report the move and wait for the
	// server's state to come back with it applied. This keeps both teammates'
	// boards identical even when they move at the same moment.
	if (board() == nullptr)
		return;
	QString uci = uciFromGeneric(board()->genericMove(move));
	if (!uci.isEmpty())
		emit moveToServer(uci);
}

void RelayHuman::onHumanMove(const Chess::GenericMove& move, const Chess::Side& side)
{
	if (board() == nullptr || side != this->side())
		return;
	if (state() != Thinking)
	{
		if (state() == Observing)
			emit wokeUp();
		return;
	}
	Chess::Move tmp(board()->moveFromGenericMove(move));
	if (!tmp.isNull() && board()->isLegalMove(tmp))
		emit moveToServer(uciFromGeneric(move));
}

RelayBuilder::RelayBuilder(const QString& name)
	: PlayerBuilder(name)
{
}

bool RelayBuilder::isHuman() const
{
	return true;
}

ChessPlayer* RelayBuilder::create(QObject* receiver,
				  const char* method,
				  QObject* parent,
				  QString* error) const
{
	Q_UNUSED(receiver);
	Q_UNUSED(method);
	Q_UNUSED(error);
	auto player = new RelayHuman(parent);
	player->setName(name());
	return player;
}

TridentOnline::TridentOnline(QObject* parent)
	: QObject(parent),
	  m_pending(nullptr),
	  m_count(0),
	  m_clockBase(0),
	  m_clockInc(0),
	  m_clockMoves(0),
	  m_clockW(0),
	  m_clockB(0),
	  m_polling(false),
	  m_queuePolling(false),
	  m_started(false),
	  m_inFlight(false)
{
	// The server holds state requests open (long poll), so this timer is only a
	// watchdog for a request that never comes back.
	m_timer.setSingleShot(true);
	m_timer.setInterval(26000);
	connect(&m_timer, &QTimer::timeout, this, &TridentOnline::abortPoll);
	m_queueTimer.setInterval(1500);
	connect(&m_queueTimer, &QTimer::timeout, this, &TridentOnline::pollQueue);
}

QString TridentOnline::base() const
{
	QString url = m_server.trimmed();
	while (url.endsWith('/'))
		url.chop(1);
	return url;
}

QNetworkRequest TridentOnline::request(const QString& path) const
{
	QNetworkRequest req(QUrl(base() + path));
	req.setHeader(QNetworkRequest::ContentTypeHeader, "application/json");
	if (!m_accountToken.isEmpty())
		req.setRawHeader("Authorization", "Bearer " + m_accountToken.toUtf8());
	return req;
}

void TridentOnline::setAccount(const QString& name, const QString& token)
{
	m_name = name;
	m_accountToken = token;
}

QString TridentOnline::server() const { return m_server; }
QString TridentOnline::room() const { return m_room; }
QString TridentOnline::token() const { return m_token; }
QString TridentOnline::color() const { return m_color; }
QString TridentOnline::playerName() const { return m_name; }
QString TridentOnline::opponentName() const { return m_opponent.isEmpty() ? tr("Opponent") : m_opponent; }
QStringList TridentOnline::initialMoves() const { return m_initialMoves; }
int TridentOnline::initialCount() const { return m_count; }
QString TridentOnline::tc() const { return m_tc; }
bool TridentOnline::isTeam() const { return m_mode == "2v2"; }
bool TridentOnline::isQueued() const { return m_queuePolling; }
int TridentOnline::clockBase() const { return m_clockBase; }
int TridentOnline::clockInc() const { return m_clockInc; }
int TridentOnline::clockMoves() const { return m_clockMoves; }
int TridentOnline::clockLeft(bool white) const { return white ? m_clockW : m_clockB; }

void TridentOnline::quickMatch(const QString& server, const QString& tc)
{
	m_server = server;
	m_tc = tc;
	m_mode = "1v1";
	if (base().isEmpty())
	{
		emit failed(tr("No server address was given."));
		return;
	}
	QJsonObject body;
	body["tc"] = tc;
	QNetworkReply* reply = m_net.post(request("/api/queue"),
		QJsonDocument(body).toJson(QJsonDocument::Compact));
	connect(reply, SIGNAL(finished()), this, SLOT(handleQueue()));
}

void TridentOnline::cancelMatch()
{
	m_queueTimer.stop();
	m_queuePolling = false;
	if (base().isEmpty())
		return;
	QNetworkReply* reply = m_net.deleteResource(request("/api/queue"));
	connect(reply, &QNetworkReply::finished, reply, &QNetworkReply::deleteLater);
}

void TridentOnline::pollQueue()
{
	if (!m_queuePolling || base().isEmpty())
		return;
	QNetworkReply* reply = m_net.get(request("/api/queue"));
	connect(reply, SIGNAL(finished()), this, SLOT(handleQueue()));
}

void TridentOnline::handleQueue()
{
	auto reply = qobject_cast<QNetworkReply*>(sender());
	if (reply == nullptr)
		return;
	reply->deleteLater();
	QJsonObject obj = replyJson(reply);
	QString error = errorText(reply, obj);
	if (!error.isEmpty())
	{
		m_queueTimer.stop();
		m_queuePolling = false;
		emit failed(error);
		return;
	}
	const QString state = obj.value("status").toString();
	if (state == "waiting")
	{
		if (!m_queuePolling)
		{
			m_queuePolling = true;
			m_queueTimer.start();
			emit queued();
		}
		return;
	}
	if (state == "matched")
	{
		m_queueTimer.stop();
		m_queuePolling = false;
		m_room = obj.value("room").toString();
		m_token = obj.value("token").toString();
		m_color = obj.value("color").toString("w");
		m_mode = "1v1";
		m_started = true;
		applyState(obj.value("state").toObject(), true);
		emit matched();
		return;
	}
	emit failed(tr("Unexpected queue response from the arena."));
}

void TridentOnline::createRoom(const QString& server, const QString& tc, const QString& mode)
{
	m_server = server;
	m_tc = tc;
	m_mode = mode;
	if (base().isEmpty())
	{
		emit failed(tr("No server address was given."));
		return;
	}
	QJsonObject body;
	body["tc"] = tc;
	if (mode == "2v2")
		body["bots"] = false;
	const QString path = (mode == "2v2") ? "/api/room2v2" : "/api/room";
	QNetworkReply* reply = m_net.post(request(path),
		QJsonDocument(body).toJson(QJsonDocument::Compact));
	connect(reply, SIGNAL(finished()), this, SLOT(handleRoom()));
}

void TridentOnline::joinRoom(const QString& server, const QString& room)
{
	m_server = server;
	if (base().isEmpty())
	{
		emit failed(tr("No server address was given."));
		return;
	}
	QJsonObject body;
	body["room"] = room.trimmed().toUpper();
	QNetworkReply* reply = m_net.post(request("/api/join"),
		QJsonDocument(body).toJson(QJsonDocument::Compact));
	connect(reply, SIGNAL(finished()), this, SLOT(handleRoom()));
}

void TridentOnline::resumeGame(const QString& server, const QString& room)
{
	m_server = server;
	if (base().isEmpty())
	{
		emit failed(tr("No server address was given."));
		return;
	}
	m_room = room.trimmed().toUpper();
	QJsonObject body;
	body["room"] = m_room;
	QNetworkReply* reply = m_net.post(request("/api/resume"),
		QJsonDocument(body).toJson(QJsonDocument::Compact));
	connect(reply, SIGNAL(finished()), this, SLOT(handleResume()));
}

void TridentOnline::findMyGames(const QString& server)
{
	m_server = server;
	if (base().isEmpty())
		return;
	QNetworkReply* reply = m_net.get(request("/api/my-games"));
	connect(reply, SIGNAL(finished()), this, SLOT(handleMyGames()));
}

void TridentOnline::handleResume()
{
	auto reply = qobject_cast<QNetworkReply*>(sender());
	if (reply == nullptr)
		return;
	reply->deleteLater();
	QJsonObject obj = replyJson(reply);
	QString error = errorText(reply, obj);
	if (!error.isEmpty())
	{
		emit failed(error);
		return;
	}
	m_room = obj.value("room").toString(m_room);
	m_token = obj.value("token").toString();
	m_color = obj.value("color").toString();
	m_mode = obj.value("mode").toString(QStringLiteral("1v1"));
	m_tc = obj.value("tc").toString(m_tc);
	QJsonObject state = obj.value("state").toObject();
	if (!state.isEmpty())
		applyState(state, true);
	const QString status = state.value("status").toString();
	if (status == "playing")
	{
		m_started = true;
		emit matched();
		emit started();
	}
	else
	{
		emit matched();
		emit ready();
	}
}

void TridentOnline::handleMyGames()
{
	auto reply = qobject_cast<QNetworkReply*>(sender());
	if (reply == nullptr)
		return;
	reply->deleteLater();
	QJsonObject obj = replyJson(reply);
	QString error = errorText(reply, obj);
	if (!error.isEmpty())
	{
		emit failed(error);
		return;
	}
	emit myGames(obj.value("games").toArray());
}

void TridentOnline::post(const QString& path, const QJsonObject& body, const char* slot)
{
	if (base().isEmpty())
	{
		emit failed(tr("No server address was given."));
		return;
	}
	QNetworkReply* reply = m_net.post(request(path),
		QJsonDocument(body).toJson(QJsonDocument::Compact));
	connect(reply, SIGNAL(finished()), this, slot);
}

void TridentOnline::handleRoom()
{
	auto reply = qobject_cast<QNetworkReply*>(sender());
	if (reply == nullptr)
		return;
	reply->deleteLater();
	QJsonObject obj = replyJson(reply);
	QString error = errorText(reply, obj);
	if (!error.isEmpty())
	{
		emit failed(error);
		return;
	}
	m_room = obj.value("room").toString();
	m_token = obj.value("token").toString();
	m_color = obj.value("color").toString(m_color);
	QJsonObject state = obj.value("state").toObject();
	if (state.contains("mode"))
		m_mode = state.value("mode").toString(m_mode);
	if (state.contains("tc") && !state.value("tc").toString().isEmpty())
		m_tc = state.value("tc").toString(m_tc);
	applyState(state, true);
	if (state.value("status").toString() == "playing")
	{
		m_started = true;
		emit started();
	}
	else
		emit ready();
}

void TridentOnline::applyState(const QJsonObject& state, bool initial)
{
	if (state.isEmpty())
		return;
	if (state.contains("room"))
		m_room = state.value("room").toString(m_room);
	if (state.contains("count"))
		m_count = state.value("count").toInt(m_count);
	if (state.contains("mode"))
		m_mode = state.value("mode").toString(m_mode);
	const QJsonObject clock = state.value("clock").toObject();
	if (!clock.isEmpty())
	{
		m_clockBase = clock.value("base").toInt();
		m_clockInc = clock.value("inc").toInt();
		m_clockMoves = clock.value("moves").toInt();
	}
	const QJsonObject clocks = state.value("clocks").toObject();
	if (!clocks.isEmpty())
	{
		m_clockW = qRound(clocks.value("w").toDouble() * 1000.0);
		m_clockB = qRound(clocks.value("b").toDouble() * 1000.0);
	}
	QString white = state.value("white").toString();
	QString black = state.value("black").toString();
	m_opponent = (m_color == "w") ? black : white;
	if (initial)
	{
		m_initialMoves.clear();
		const QJsonArray moves = state.value("moves").toArray();
		for (const QJsonValue& value : moves)
			m_initialMoves.append(value.toString());
	}
	emit stateChanged(state);
}

void TridentOnline::startPolling()
{
	if (m_polling || m_room.isEmpty())
		return;
	m_polling = true;
	poll();
}

void TridentOnline::stopPolling()
{
	m_polling = false;
	m_timer.stop();
}

void TridentOnline::abortPoll()
{
	// A held request that never answered. Dropping it triggers finished(),
	// which reschedules the next poll.
	if (m_pending != nullptr)
		m_pending->abort();
}

void TridentOnline::poll()
{
	if (!m_polling || m_room.isEmpty() || m_inFlight)
		return;
	QUrl url(base() + "/api/state");
	QUrlQuery query;
	query.addQueryItem("room", m_room);
	query.addQueryItem("since", QString::number(m_count));
	query.addQueryItem("token", m_token);
	// Long poll: the arena answers the moment there is something new, so a
	// move costs one round trip instead of up to a poll interval of clock
	// time that was never spent thinking.
	query.addQueryItem("wait", "15");
	url.setQuery(query);
	QNetworkReply* reply = m_net.get(QNetworkRequest(url));
	m_pending = reply;
	m_inFlight = true;
	m_timer.start();
	connect(reply, SIGNAL(finished()), this, SLOT(handleState()));
}

void TridentOnline::handleState()
{
	auto reply = qobject_cast<QNetworkReply*>(sender());
	if (reply == nullptr)
		return;
	if (m_pending == reply)
		m_pending = nullptr;
	m_inFlight = false;
	m_timer.stop();
	reply->deleteLater();
	if (!m_polling)
		return;
	QJsonObject obj = replyJson(reply);
	if (!errorText(reply, obj).isEmpty())
	{
		QTimer::singleShot(1000, this, &TridentOnline::poll);
		return;
	}
	QStringList moves;
	const QJsonArray array = obj.value("moves").toArray();
	for (const QJsonValue& value : array)
		moves.append(value.toString());
	applyState(obj, false);
	if (!moves.isEmpty())
		emit movesReceived(moves);
	const QString status = obj.value("status").toString();
	if (status == "playing" && !m_started)
	{
		m_started = true;
		emit started();
	}
	else if (status == "finished")
	{
		stopPolling();
		emit gameOver(obj.value("result").toString());
		return;
	}
	QTimer::singleShot(20, this, &TridentOnline::poll);
}

void TridentOnline::sendMove(const QString& uci)
{
	if (m_room.isEmpty() || m_token.isEmpty() || uci.isEmpty())
		return;
	QJsonObject body;
	body["room"] = m_room;
	body["token"] = m_token;
	body["uci"] = uci;
	QNetworkReply* reply = m_net.post(request("/api/move"),
		QJsonDocument(body).toJson(QJsonDocument::Compact));
	connect(reply, SIGNAL(finished()), this, SLOT(handleMove()));
}

void TridentOnline::handleMove()
{
	auto reply = qobject_cast<QNetworkReply*>(sender());
	if (reply == nullptr)
		return;
	reply->deleteLater();
	QJsonObject obj = replyJson(reply);
	QString error = errorText(reply, obj);
	if (!error.isEmpty())
	{
		emit failed(error);
		return;
	}
	QStringList moves;
	if (m_mode == "2v2")
	{
		const QJsonArray array = obj.value("moves").toArray();
		for (int i = m_count; i < array.size(); ++i)
			moves.append(array.at(i).toString());
	}
	applyState(obj, false);
	if (!moves.isEmpty())
		emit movesReceived(moves);
	const QString status = obj.value("status").toString();
	if (status == "playing" && !m_started)
	{
		m_started = true;
		emit started();
	}
	else if (status == "finished")
	{
		stopPolling();
		emit gameOver(obj.value("result").toString());
	}
}

void TridentOnline::reportResult(const QString& result)
{
	if (m_room.isEmpty() || m_token.isEmpty())
		return;
	QJsonObject body;
	body["room"] = m_room;
	body["token"] = m_token;
	body["result"] = result;
	QNetworkReply* reply = m_net.post(request("/api/end"),
		QJsonDocument(body).toJson(QJsonDocument::Compact));
	connect(reply, &QNetworkReply::finished, reply, &QNetworkReply::deleteLater);
}

void TridentOnline::sendChat(const QString& text)
{
	if (m_room.isEmpty() || m_token.isEmpty() || text.trimmed().isEmpty())
		return;
	QJsonObject body;
	body["room"] = m_room;
	body["token"] = m_token;
	body["text"] = text;
	post("/api/chat", body, SLOT(handleAction()));
}

void TridentOnline::setDrawAction(const QString& action)
{
	if (m_room.isEmpty() || m_token.isEmpty())
		return;
	QJsonObject body;
	body["room"] = m_room;
	body["token"] = m_token;
	body["action"] = action;
	post("/api/draw", body, SLOT(handleAction()));
}

void TridentOnline::resignGame()
{
	if (m_room.isEmpty() || m_token.isEmpty())
		return;
	QJsonObject body;
	body["room"] = m_room;
	body["token"] = m_token;
	post("/api/resign", body, SLOT(handleAction()));
}

void TridentOnline::abortGame()
{
	if (m_room.isEmpty() || m_token.isEmpty())
		return;
	QJsonObject body;
	body["room"] = m_room;
	body["token"] = m_token;
	post("/api/abort", body, SLOT(handleAction()));
}

void TridentOnline::sendReport(const QString& reason)
{
	if (m_room.isEmpty() || m_token.isEmpty() || reason.trimmed().isEmpty())
		return;
	QJsonObject body;
	body["room"] = m_room;
	body["token"] = m_token;
	body["reason"] = reason;
	post("/api/report", body, SLOT(handleAction()));
}

void TridentOnline::handleAction()
{
	auto reply = qobject_cast<QNetworkReply*>(sender());
	if (reply == nullptr)
		return;
	reply->deleteLater();
	QJsonObject obj = replyJson(reply);
	QString error = errorText(reply, obj);
	if (!error.isEmpty())
	{
		emit failed(error);
		return;
	}
	QJsonValue state = obj.value("state");
	if (state.isObject())
	{
		QJsonObject st = state.toObject();
		applyState(st, false);
		emit stateChanged(st);
		const QString status = st.value("status").toString();
		if (status == "finished")
		{
			stopPolling();
			emit gameOver(st.value("result").toString());
		}
	}
	emit actionDone(m_room);
}

TridentAvatar::TridentAvatar(QWidget* parent)
	: QLabel(parent),
	  m_size(64),
	  m_updated(0)
{
	setFixedSize(m_size, m_size);
	setCursor(Qt::PointingHandCursor);
	setAlignment(Qt::AlignCenter);
}

void TridentAvatar::setUser(const QString& name, qint64 updated, int size)
{
	m_name = name;
	m_updated = updated;
	if (size > 0 && size != m_size)
	{
		m_size = size;
		setFixedSize(size, size);
	}
	if (name.isEmpty())
	{
		m_image = QImage();
		render();
		return;
	}
	reload();
}

void TridentAvatar::setPicture(const QImage& image)
{
	m_image = image;
	render();
}

void TridentAvatar::reload()
{
	QUrl url(QString(TRIDENT_ARENA_URL) + "/api/avatar/"
		 + QString::fromUtf8(QUrl::toPercentEncoding(m_name)));
	QUrlQuery query;
	query.addQueryItem("v", QString::number(m_updated));
	url.setQuery(query);
	QNetworkReply* reply = m_net.get(QNetworkRequest(url));
	connect(reply, &QNetworkReply::finished, this, [this, reply]()
	{
		QByteArray data = reply->readAll();
		reply->deleteLater();
		QImage image;
		if (image.loadFromData(data))
		{
			m_image = image;
			render();
		}
	});
}

void TridentAvatar::render()
{
	QPixmap target(m_size, m_size);
	target.fill(Qt::transparent);
	QPainter painter(&target);
	painter.setRenderHint(QPainter::Antialiasing, true);
	QPainterPath path;
	path.addEllipse(0, 0, m_size, m_size);
	painter.setClipPath(path);

	if (m_image.isNull())
	{
		QColor colour = QColor::fromHsv(qHash(m_name.isEmpty() ? QStringLiteral("?") : m_name) % 360,
						150, 165);
		painter.fillPath(path, colour);
		QString initials;
		const QStringList parts = m_name.split(' ', Qt::SkipEmptyParts);
		for (const QString& part : parts)
		{
			initials += part.left(1).toUpper();
			if (initials.size() == 2)
				break;
		}
		if (initials.isEmpty())
			initials = QStringLiteral("?");
		QFont f = font();
		f.setBold(true);
		f.setPixelSize(qMax(14, m_size / 2));
		painter.setFont(f);
		painter.setPen(Qt::white);
		painter.drawText(QRectF(0, 0, m_size, m_size), Qt::AlignCenter, initials);
	}
	else
	{
		QImage scaled = m_image.scaled(m_size, m_size,
					       Qt::KeepAspectRatioByExpanding,
					       Qt::SmoothTransformation);
		const int x = (scaled.width() - m_size) / 2;
		const int y = (scaled.height() - m_size) / 2;
		painter.drawImage(QPoint(0, 0), scaled.copy(x, y, m_size, m_size));
	}
	painter.end();
	setPixmap(target);
}

void TridentAvatar::mousePressEvent(QMouseEvent* event)
{
	Q_UNUSED(event);
	emit clicked();
}

TridentLoginDialog::TridentLoginDialog(QWidget* parent)
	: QDialog(parent),
	  m_name(new QLineEdit(this)),
	  m_password(new QLineEdit(this)),
	  m_status(new QLabel(this)),
	  m_login(new QPushButton(tr("Log in"), this)),
	  m_create(new QPushButton(tr("Create account"), this)),
	  m_loggedIn(false)
{
	setWindowTitle(tr("Sign in to Trident"));
	m_password->setEchoMode(QLineEdit::Password);
	m_name->setPlaceholderText(tr("Username"));
	m_password->setPlaceholderText(tr("Password (8+ characters)"));
	m_name->setMinimumWidth(240);

	auto title = new QLabel(tr("<b>Online play needs an account</b>"), this);
	auto note = new QLabel(tr("Ratings, leaderboards and team games all live on the "
				  "Arena. Local games never touch your rating."), this);
	note->setWordWrap(true);
	note->setStyleSheet("color: #666;");
	m_status->setWordWrap(true);

	auto buttons = new QHBoxLayout;
	buttons->addWidget(m_create);
	buttons->addStretch();
	buttons->addWidget(m_login);

	auto layout = new QVBoxLayout(this);
	layout->addWidget(title);
	layout->addWidget(note);
	layout->addSpacing(6);
	layout->addWidget(m_name);
	layout->addWidget(m_password);
	layout->addLayout(buttons);
	layout->addWidget(m_status);
	auto closeBox = new QDialogButtonBox(QDialogButtonBox::Cancel, this);
	layout->addWidget(closeBox);

	connect(closeBox, &QDialogButtonBox::rejected, this, &QDialog::reject);
	connect(m_login, &QPushButton::clicked, this, &TridentLoginDialog::login);
	connect(m_create, &QPushButton::clicked, this, &TridentLoginDialog::createAccount);
	connect(m_password, &QLineEdit::returnPressed, this, &TridentLoginDialog::login);
}

bool TridentLoginDialog::loggedIn() const
{
	return m_loggedIn;
}

void TridentLoginDialog::login()
{
	submit(false);
}

void TridentLoginDialog::createAccount()
{
	submit(true);
}

void TridentLoginDialog::submit(bool create)
{
	const QString name = m_name->text().trimmed();
	const QString password = m_password->text();
	if (name.isEmpty() || password.isEmpty())
	{
		m_status->setText(tr("Enter a username and a password."));
		return;
	}
	m_login->setEnabled(false);
	m_create->setEnabled(false);
	m_status->setText(create ? tr("Creating account...") : tr("Logging in..."));

	QJsonObject body;
	body["username"] = name;
	body["password"] = password;
	QNetworkRequest request(QUrl(QString(TRIDENT_ARENA_URL)
				     + (create ? "/api/register" : "/api/login")));
	request.setHeader(QNetworkRequest::ContentTypeHeader, "application/json");
	QNetworkReply* reply = m_net.post(request,
		QJsonDocument(body).toJson(QJsonDocument::Compact));
	connect(reply, SIGNAL(finished()), this, SLOT(handleReply()));
}

void TridentLoginDialog::handleReply()
{
	auto reply = qobject_cast<QNetworkReply*>(sender());
	if (reply == nullptr)
		return;
	reply->deleteLater();
	QJsonObject obj = replyJson(reply);
	QString error = errorText(reply, obj);
	m_login->setEnabled(true);
	m_create->setEnabled(true);
	if (!error.isEmpty())
	{
		m_status->setText(error);
		return;
	}
	const QString token = obj.value("token").toString();
	const QString name = obj.value("user").toObject().value("name").toString();
	if (token.isEmpty() || name.isEmpty())
	{
		m_status->setText(tr("The server sent an unexpected reply."));
		return;
	}
	Trident::setSession(token, name);
	m_loggedIn = true;
	accept();
}

TridentProfileDialog::TridentProfileDialog(QWidget* parent)
	: QDialog(parent),
	  m_avatar(new TridentAvatar(this)),
	  m_name(new QLabel(this)),
	  m_ratings(new QLabel(this)),
	  m_status(new QLabel(this)),
	  m_upload(new QPushButton(tr("Change picture..."), this)),
	  m_logout(new QPushButton(tr("Log out"), this))
{
	setWindowTitle(tr("My profile"));
	resize(420, 320);
	m_avatar->setUser(Trident::sessionName(), 0, 96);
	QFont nameFont = m_name->font();
	nameFont.setBold(true);
	nameFont.setPointSize(nameFont.pointSize() + 4);
	m_name->setFont(nameFont);
	m_ratings->setWordWrap(true);
	m_status->setWordWrap(true);
	m_status->setStyleSheet("color: #666;");

	auto top = new QHBoxLayout;
	top->addWidget(m_avatar);
	auto info = new QVBoxLayout;
	info->addWidget(m_name);
	info->addWidget(m_ratings);
	top->addLayout(info, 1);

	auto buttons = new QHBoxLayout;
	buttons->addWidget(m_upload);
	buttons->addStretch();
	buttons->addWidget(m_logout);

	auto layout = new QVBoxLayout(this);
	layout->addLayout(top);
	layout->addLayout(buttons);
	layout->addWidget(m_status);
	auto closeBox = new QDialogButtonBox(QDialogButtonBox::Close, this);
	layout->addWidget(closeBox);

	connect(closeBox, &QDialogButtonBox::rejected, this, &QDialog::reject);
	connect(m_avatar, &TridentAvatar::clicked, this, &TridentProfileDialog::uploadAvatar);
	connect(m_upload, &QPushButton::clicked, this, &TridentProfileDialog::uploadAvatar);
	connect(m_logout, &QPushButton::clicked, this, [this]()
	{
		Trident::clearSession();
		accept();
	});

	m_name->setText(Trident::sessionName());
	loadMe();
}

void TridentProfileDialog::loadMe()
{
	QNetworkRequest request(QUrl(QString(TRIDENT_ARENA_URL) + "/api/me"));
	request.setRawHeader("Authorization", "Bearer " + Trident::sessionToken().toUtf8());
	QNetworkReply* reply = m_net.get(request);
	connect(reply, SIGNAL(finished()), this, SLOT(handleMe()));
}

void TridentProfileDialog::handleMe()
{
	auto reply = qobject_cast<QNetworkReply*>(sender());
	if (reply == nullptr)
		return;
	reply->deleteLater();
	QJsonObject obj = replyJson(reply);
	if (!errorText(reply, obj).isEmpty())
	{
		m_status->setText(tr("Could not load ratings."));
		return;
	}
	QJsonObject user = obj.value("user").toObject();
	m_name->setText(user.value("name").toString(Trident::sessionName()));
	const QJsonObject avatar = user.value("avatar").toObject();
	m_avatar->setUser(m_name->text(), qint64(avatar.value("updated").toDouble()), 96);

	const QJsonObject ratings = user.value("ratings").toObject();
	QStringList lines;
	const QStringList keys = {"bullet", "blitz", "classical", "team4"};
	for (const QString& key : keys)
	{
		if (!ratings.contains(key))
			continue;
		QJsonObject r = ratings.value(key).toObject();
		QString label = key == "team4" ? tr("Teams 2v2") : key.left(1).toUpper() + key.mid(1);
		lines.append(QString("%1  %2  (%3 games)")
			     .arg(label, -12)
			     .arg(r.value("rating").toInt())
			     .arg(r.value("games").toInt()));
	}
	if (lines.isEmpty())
		lines.append(tr("No rated games yet. Play one online to get a rating."));
	m_ratings->setText(lines.join("\n"));
}

void TridentProfileDialog::uploadAvatar()
{
	const QString path = QFileDialog::getOpenFileName(this, tr("Choose a profile picture"),
		QString(), tr("Images (*.png *.jpg *.jpeg *.webp)"));
	if (path.isEmpty())
		return;
	QFile file(path);
	if (!file.open(QIODevice::ReadOnly))
	{
		m_status->setText(tr("Could not read that file."));
		return;
	}
	QByteArray data = file.readAll();
	file.close();
	if (data.size() > 300000)
	{
		m_status->setText(tr("That picture is too large (maximum 300 KB)."));
		return;
	}
	m_status->setText(tr("Uploading..."));
	QJsonObject body;
	body["image"] = QString::fromLatin1(data.toBase64());
	QNetworkRequest request(QUrl(QString(TRIDENT_ARENA_URL) + "/api/avatar"));
	request.setHeader(QNetworkRequest::ContentTypeHeader, "application/json");
	request.setRawHeader("Authorization", "Bearer " + Trident::sessionToken().toUtf8());
	QNetworkReply* reply = m_net.post(request,
		QJsonDocument(body).toJson(QJsonDocument::Compact));
	connect(reply, SIGNAL(finished()), this, SLOT(handleAvatar()));
}

void TridentProfileDialog::handleAvatar()
{
	auto reply = qobject_cast<QNetworkReply*>(sender());
	if (reply == nullptr)
		return;
	reply->deleteLater();
	QJsonObject obj = replyJson(reply);
	QString error = errorText(reply, obj);
	if (!error.isEmpty())
	{
		m_status->setText(error);
		return;
	}
	m_status->setText(tr("Picture updated."));
	const qint64 updated = qint64(obj.value("avatar").toObject().value("updated").toDouble());
	m_avatar->setUser(Trident::sessionName(), updated, 96);
}

TridentOnlineDialog::TridentOnlineDialog(QWidget* parent)
	: QDialog(parent),
	  m_online(new TridentOnline(this)),
	  m_avatar(new TridentAvatar(this)),
	  m_account(new QLabel(this)),
	  m_mode(new QComboBox(this)),
	  m_tc(new QComboBox(this)),
	  m_server(new QLineEdit(TRIDENT_ARENA_URL, this)),
	  m_room(new QLineEdit(this)),
	  m_status(new QLabel(this)),
	  m_code(new QLabel(this)),
	  m_seats(new QListWidget(this)),
	  m_quick(new QPushButton(tr("Quick match"), this)),
	  m_create(new QPushButton(tr("Create room"), this)),
	  m_join(new QPushButton(tr("Join"), this)),
	  m_resume(new QPushButton(tr("Resume game"), this)),
	  m_profile(new QPushButton(tr("Profile"), this)),
	  m_chosenTeam(false)
{
	setWindowTitle(tr("Play online"));
	resize(520, 620);
	m_online->setAccount(Trident::sessionName(), Trident::sessionToken());

	m_avatar->setUser(Trident::sessionName(), 0, 52);
	QFont accountFont = m_account->font();
	accountFont.setBold(true);
	accountFont.setPointSize(accountFont.pointSize() + 2);
	m_account->setFont(accountFont);
	m_account->setText(Trident::sessionName());

	auto accountBox = new QVBoxLayout;
	accountBox->addWidget(m_account);
	auto subtitle = new QLabel(tr("Signed in to the Trident Arena"), this);
	subtitle->setStyleSheet("color: #666;");
	accountBox->addWidget(subtitle);
	auto header = new QHBoxLayout;
	header->addWidget(m_avatar);
	header->addLayout(accountBox, 1);
	header->addWidget(m_profile);

	m_server->setReadOnly(true);
	m_server->setToolTip(tr("The online server is fixed and shown for transparency."));

	m_mode->addItem(tr("1 vs 1"), "1v1");
	m_mode->addItem(tr("Teams 2 vs 2 (shared clock)"), "2v2");
	m_tc->addItem(tr("Bullet 1+0"), "bullet");
	m_tc->addItem(tr("Blitz 3+0"), "blitz");
	m_tc->addItem(tr("Classical 40/15"), "classical");

	m_room->setPlaceholderText(tr("Room code (e.g. ABC123)"));
	m_code->setTextInteractionFlags(Qt::TextSelectableByMouse);
	QFont codeFont("Monospace");
	codeFont.setPointSize(codeFont.pointSize() + 6);
	codeFont.setBold(true);
	m_code->setFont(codeFont);
	m_code->setAlignment(Qt::AlignCenter);
	m_code->hide();
	m_seats->setMaximumHeight(120);
	m_seats->hide();
	m_status->setWordWrap(true);
	m_status->setText(tr("Choose a mode and time control."));

	auto form = new QFormLayout;
	form->addRow(tr("Server (fixed)"), m_server);
	form->addRow(tr("Mode"), m_mode);
	form->addRow(tr("Time control"), m_tc);
	form->addRow(tr("Room code"), m_room);

	m_resume->hide();
	auto buttons = new QHBoxLayout;
	buttons->addWidget(m_quick);
	buttons->addWidget(m_create);
	buttons->addWidget(m_join);
	buttons->addWidget(m_resume);

	auto note = new QLabel(tr("Online games are rated and require this account. "
				  "Games played locally are never rated."), this);
	note->setWordWrap(true);
	note->setStyleSheet("color: #666;");

	auto layout = new QVBoxLayout(this);
	layout->addLayout(header);
	layout->addLayout(form);
	layout->addLayout(buttons);
	layout->addWidget(m_code);
	layout->addWidget(m_seats);
	layout->addWidget(m_status);
	layout->addWidget(note);
	auto closeBox = new QDialogButtonBox(QDialogButtonBox::Close, this);
	layout->addWidget(closeBox);

	connect(closeBox, &QDialogButtonBox::rejected, this, &QDialog::reject);
	connect(m_quick, &QPushButton::clicked, this, &TridentOnlineDialog::quickMatch);
	connect(m_create, &QPushButton::clicked, this, &TridentOnlineDialog::createRoom);
	connect(m_join, &QPushButton::clicked, this, &TridentOnlineDialog::joinRoom);
	connect(m_resume, &QPushButton::clicked, this, &TridentOnlineDialog::resumeClicked);
	connect(m_profile, &QPushButton::clicked, this, &TridentOnlineDialog::openProfile);
	connect(m_mode, QOverload<int>::of(&QComboBox::currentIndexChanged),
		this, &TridentOnlineDialog::updateMode);
	connect(m_online, &TridentOnline::ready, this, &TridentOnlineDialog::onReady);
	connect(m_online, &TridentOnline::started, this, &TridentOnlineDialog::onStarted);
	connect(m_online, &TridentOnline::matched, this, &TridentOnlineDialog::onMatched);
	connect(m_online, &TridentOnline::failed, this, &TridentOnlineDialog::onFailed);
	connect(m_online, &TridentOnline::stateChanged, this, &TridentOnlineDialog::onState);
	connect(m_online, &TridentOnline::myGames, this, &TridentOnlineDialog::onMyGames);
	connect(this, &QDialog::rejected, m_online, &TridentOnline::cancelMatch);

	updateMode();
	if (Trident::loggedIn())
		m_online->findMyGames(m_server->text());
}

void TridentOnlineDialog::updateMode()
{
	const bool team = m_mode->currentData().toString() == "2v2";
	m_quick->setEnabled(!team);
	m_quick->setToolTip(team ? tr("Teams rooms are created and joined by code.") : QString());
	m_seats->setVisible(team);
}

void TridentOnlineDialog::quickMatch()
{
	m_quick->setEnabled(false);
	m_create->setEnabled(false);
	m_join->setEnabled(false);
	m_status->setText(tr("Searching for an opponent..."));
	m_online->setAccount(Trident::sessionName(), Trident::sessionToken());
	m_online->quickMatch(m_server->text(), m_tc->currentData().toString());
	connect(m_online, &TridentOnline::queued, this, [this]()
	{
		m_status->setText(tr("Searching for an opponent... (press Close to cancel)"));
	}, Qt::UniqueConnection);
}

void TridentOnlineDialog::createRoom()
{
	m_quick->setEnabled(false);
	m_create->setEnabled(false);
	m_join->setEnabled(false);
	m_status->setText(tr("Creating room..."));
	m_online->setAccount(Trident::sessionName(), Trident::sessionToken());
	m_online->createRoom(m_server->text(), m_tc->currentData().toString(),
			     m_mode->currentData().toString());
}

void TridentOnlineDialog::joinRoom()
{
	const QString code = m_room->text().trimmed().toUpper();
	if (code.isEmpty())
	{
		m_status->setText(tr("Enter the room code first."));
		return;
	}
	m_quick->setEnabled(false);
	m_create->setEnabled(false);
	m_join->setEnabled(false);
	m_status->setText(tr("Joining room..."));
	m_online->setAccount(Trident::sessionName(), Trident::sessionToken());
	m_online->joinRoom(m_server->text(), code);
}

void TridentOnlineDialog::resumeClicked()
{
	if (m_resumeRoom.isEmpty())
		return;
	m_quick->setEnabled(false);
	m_create->setEnabled(false);
	m_join->setEnabled(false);
	m_resume->setEnabled(false);
	m_status->setStyleSheet("");
	m_status->setText(tr("Resuming your game..."));
	m_online->setAccount(Trident::sessionName(), Trident::sessionToken());
	m_online->resumeGame(m_server->text(), m_resumeRoom);
}

void TridentOnlineDialog::onMyGames(const QJsonArray& games)
{
	if (games.isEmpty())
	{
		m_resume->hide();
		return;
	}
	const QJsonObject game = games.first().toObject();
	m_resumeRoom = game.value("room").toString();
	const QString opponent = game.value("opponent").toString();
	m_resume->setText(opponent.isEmpty()
		? tr("Resume game in %1").arg(m_resumeRoom)
		: tr("Resume %1 vs %2").arg(m_resumeRoom, opponent));
	m_resume->show();
	m_status->setText(tr("You have a game in progress."));
}

void TridentOnlineDialog::openProfile()
{
	TridentProfileDialog dialog(this);
	dialog.exec();
	m_account->setText(Trident::sessionName());
	m_avatar->setUser(Trident::sessionName(), 0, 52);
}

void TridentOnlineDialog::onMatched()
{
	m_chosenColor = m_online->color();
	m_chosenTeam = m_online->isTeam();
	accept();
}

void TridentOnlineDialog::onStarted()
{
	m_chosenColor = m_online->color();
	m_chosenTeam = m_online->isTeam();
	accept();
}

void TridentOnlineDialog::onReady()
{
	m_code->setText(tr("Room code: %1").arg(m_online->room()));
	m_code->show();
	m_status->setText(tr("Waiting for opponents... share the code."));
	m_seats->setVisible(true);
	m_online->startPolling();
}

void TridentOnlineDialog::onState(const QJsonObject& state)
{
	const QJsonArray seats = state.value("seats").toArray();
	if (!seats.isEmpty())
	{
		m_seats->clear();
		int filled = 0;
		for (const QJsonValue& value : seats)
		{
			QJsonObject seat = value.toObject();
			++filled;
			const QString team = seat.value("team").toString() == "w" ? tr("White") : tr("Black");
			QString name = seat.value("name").toString();
			if (seat.value("bot").toBool())
				name += tr(" (bot)");
			m_seats->addItem(QString("%1. %2 — %3")
					 .arg(seat.value("seat").toInt())
					 .arg(name, team));
		}
		m_seats->addItem(tr("Filled seats: %1 / 4").arg(filled));
	}
	const QString status = state.value("status").toString();
	if (status == "playing")
	{
		m_status->setText(tr("Game starting..."));
	}
}

void TridentOnlineDialog::onFailed(const QString& message)
{
	m_quick->setEnabled(m_mode->currentData().toString() != "2v2");
	m_create->setEnabled(true);
	m_join->setEnabled(true);
	m_status->setStyleSheet("color: #b00;");
	m_status->setText(message);
	if (message.contains("login", Qt::CaseInsensitive))
	{
		TridentLoginDialog login(this);
		if (login.exec() == QDialog::Accepted && login.loggedIn())
		{
			m_online->setAccount(Trident::sessionName(), Trident::sessionToken());
			m_account->setText(Trident::sessionName());
			m_avatar->setUser(Trident::sessionName(), 0, 52);
			m_status->setStyleSheet("");
			m_status->setText(tr("Signed in. Try again."));
		}
	}
}

TridentOnline* TridentOnlineDialog::takeOnline()
{
	TridentOnline* online = m_online;
	m_online = nullptr;
	online->setParent(nullptr);
	return online;
}

QString TridentOnlineDialog::color() const
{
	return m_chosenColor;
}

QStringList TridentOnlineDialog::initialMoves() const
{
	return m_online ? m_online->initialMoves() : QStringList();
}

int TridentOnlineDialog::initialCount() const
{
	return m_online ? m_online->initialCount() : 0;
}

bool TridentOnlineDialog::isTeam() const
{
	return m_chosenTeam;
}

TridentGamePanel::TridentGamePanel(TridentOnline* online, QWidget* parent)
	: QWidget(parent),
	  m_online(online),
	  m_chat(new QTextBrowser(this)),
	  m_input(new QLineEdit(this)),
	  m_send(new QPushButton(tr("Send"), this)),
	  m_draw(new QPushButton(tr("Offer draw"), this)),
	  m_resign(new QPushButton(tr("Resign"), this)),
	  m_abort(new QPushButton(tr("Abort"), this)),
	  m_report(new QPushButton(tr("Report"), this)),
	  m_whiteName(new QLabel(this)),
	  m_blackName(new QLabel(this)),
	  m_whiteClock(new QLabel(this)),
	  m_blackClock(new QLabel(this)),
	  m_status(new QLabel(this)),
	  m_lastChat(0),
	  m_moves(0),
	  m_clockW(0.0),
	  m_clockB(0.0),
	  m_turn(QStringLiteral("w")),
	  m_stateAt(0),
	  m_ourColor(online != nullptr ? online->color() : QString()),
	  m_finished(false)
{
	setMinimumWidth(300);
	setWindowTitle(tr("Game"));

	auto clockFont = QFont(QStringLiteral("monospace"));
	clockFont.setPointSize(20);
	clockFont.setBold(true);
	for (QLabel* clock : { m_whiteClock, m_blackClock })
	{
		clock->setFont(clockFont);
		clock->setAlignment(Qt::AlignCenter);
	}
	QFont nameFont = m_whiteName->font();
	nameFont.setBold(true);
	m_whiteName->setFont(nameFont);
	m_blackName->setFont(nameFont);
	m_whiteName->setAlignment(Qt::AlignCenter);
	m_blackName->setAlignment(Qt::AlignCenter);
	m_status->setWordWrap(true);
	m_status->setAlignment(Qt::AlignCenter);

	auto clocks = new QGridLayout;
	clocks->addWidget(m_whiteName, 0, 0);
	clocks->addWidget(m_blackName, 0, 1);
	clocks->addWidget(m_whiteClock, 1, 0);
	clocks->addWidget(m_blackClock, 1, 1);
	clocks->setColumnStretch(0, 1);
	clocks->setColumnStretch(1, 1);

	m_chat->setReadOnly(true);
	m_chat->setOpenExternalLinks(false);
	m_chat->setStyleSheet(QStringLiteral(
		"QTextBrowser { background: palette(base); border: 1px solid palette(mid); "
		"border-radius: 6px; padding: 4px; }"));

	m_input->setPlaceholderText(tr("Say something friendly..."));
	m_input->setMaxLength(500);
	connect(m_input, &QLineEdit::returnPressed, this, &TridentGamePanel::sendChat);
	connect(m_send, &QPushButton::clicked, this, &TridentGamePanel::sendChat);
	connect(m_draw, &QPushButton::clicked, this, &TridentGamePanel::drawClicked);
	connect(m_resign, &QPushButton::clicked, this, &TridentGamePanel::resignClicked);
	connect(m_abort, &QPushButton::clicked, this, &TridentGamePanel::abortClicked);
	connect(m_report, &QPushButton::clicked, this, &TridentGamePanel::reportClicked);

	auto inputRow = new QHBoxLayout;
	inputRow->addWidget(m_input, 1);
	inputRow->addWidget(m_send);

	auto buttons = new QHBoxLayout;
	buttons->addWidget(m_draw);
	buttons->addWidget(m_resign);
	buttons->addWidget(m_abort);
	buttons->addWidget(m_report);

	auto layout = new QVBoxLayout(this);
	layout->addLayout(clocks);
	layout->addWidget(m_status);
	layout->addWidget(m_chat, 1);
	layout->addLayout(inputRow);
	layout->addLayout(buttons);

	if (online != nullptr)
	{
		connect(online, &TridentOnline::stateChanged, this, &TridentGamePanel::onState);
		connect(online, &TridentOnline::gameOver, this, &TridentGamePanel::onGameOver);
		connect(online, &TridentOnline::failed, this, [this](const QString& message)
		{
			addSystem(tr("Server: %1").arg(message));
		});
	}

	m_chatTimer.setInterval(2500);
	connect(&m_chatTimer, &QTimer::timeout, this, &TridentGamePanel::pollChat);
	m_chatTimer.start();
	m_tickTimer.setInterval(200);
	connect(&m_tickTimer, &QTimer::timeout, this, &TridentGamePanel::tickClocks);
	m_tickTimer.start();
	pollChat();
	updateButtons();
}

QString TridentGamePanel::room() const
{
	return m_online != nullptr ? m_online->room() : QString();
}

QString TridentGamePanel::server() const
{
	QString server = m_online != nullptr ? m_online->server() : QString();
	while (server.endsWith(QLatin1Char('/')))
		server.chop(1);
	return server;
}

QNetworkRequest TridentGamePanel::request(const QString& path) const
{
	QNetworkRequest req(QUrl(server() + path));
	req.setHeader(QNetworkRequest::ContentTypeHeader, "application/json");
	if (Trident::loggedIn())
		req.setRawHeader("Authorization",
			"Bearer " + Trident::sessionToken().toUtf8());
	return req;
}

void TridentGamePanel::addSystem(const QString& text)
{
	m_chat->append(QStringLiteral("<div style=\"color:palette(mid); font-style:italic;\">%1</div>")
		.arg(text.toHtmlEscaped()));
}

void TridentGamePanel::addMessage(const QString& name, const QString& text)
{
	const bool ours = name == (m_online != nullptr ? m_online->playerName() : QString());
	const QString color = ours ? QStringLiteral("palette(highlight)")
		: QStringLiteral("palette(link)");
	m_chat->append(QStringLiteral(
		"<div><span style=\"color:%1; font-weight:bold;\">%2</span> "
		"<span>%3</span></div>")
		.arg(color, name.toHtmlEscaped(), text.toHtmlEscaped()));
}

void TridentGamePanel::pollChat()
{
	if (room().isEmpty())
		return;
	QUrlQuery q;
	q.addQueryItem("room", room());
	q.addQueryItem("since", QString::number(m_lastChat));
	QNetworkReply* reply = m_net.get(request("/api/chat?" + q.toString()));
	connect(reply, &QNetworkReply::finished, this, &TridentGamePanel::chatReply);
}

void TridentGamePanel::chatReply()
{
	auto reply = qobject_cast<QNetworkReply*>(sender());
	if (reply == nullptr)
		return;
	reply->deleteLater();
	QJsonObject obj = replyJson(reply);
	const QJsonArray messages = obj.value("messages").toArray();
	for (const QJsonValue& value : messages)
	{
		const QJsonObject message = value.toObject();
		m_lastChat = qMax(m_lastChat, qint64(message.value("id").toDouble()));
		addMessage(message.value("name").toString(), message.value("text").toString());
	}
}

void TridentGamePanel::sendChat()
{
	if (m_online == nullptr || m_finished)
		return;
	const QString text = m_input->text().trimmed();
	if (text.isEmpty())
		return;
	m_online->sendChat(text);
	m_input->clear();
	QTimer::singleShot(350, this, &TridentGamePanel::pollChat);
}

void TridentGamePanel::drawClicked()
{
	if (m_online == nullptr || m_finished)
		return;
	if (!m_offer.isEmpty() && m_offer != m_ourColor)
	{
		m_online->setDrawAction("accept");
		return;
	}
	m_online->setDrawAction("offer");
	addSystem(tr("Draw offered."));
}

void TridentGamePanel::resignClicked()
{
	if (m_online == nullptr || m_finished)
		return;
	if (QMessageBox::question(this, tr("Resign"),
		tr("Resign this game? It counts as a loss.")) != QMessageBox::Yes)
		return;
	m_online->resignGame();
}

void TridentGamePanel::abortClicked()
{
	if (m_online == nullptr || m_finished)
		return;
	m_online->abortGame();
}

void TridentGamePanel::reportClicked()
{
	if (m_online == nullptr)
		return;
	bool ok = false;
	const QString reason = QInputDialog::getMultiLineText(this, tr("Report a player"),
		tr("What happened? This goes to the moderators with the game record."),
		QString(), &ok);
	if (!ok || reason.trimmed().isEmpty())
		return;
	m_online->sendReport(reason.trimmed());
	addSystem(tr("Report sent. Thank you."));
}

void TridentGamePanel::tickClocks()
{
	if (m_finished || m_stateAt == 0)
		return;
	const double elapsed =
		(QDateTime::currentMSecsSinceEpoch() - m_stateAt) / 1000.0;
	const bool whiteToMove = m_turn == QLatin1String("w");
	m_whiteClock->setText(formatClock(m_clockW - (whiteToMove ? elapsed : 0.0)));
	m_blackClock->setText(formatClock(m_clockB - (whiteToMove ? 0.0 : elapsed)));
}

void TridentGamePanel::onState(const QJsonObject& state)
{
	const QJsonObject clocks = state.value("clocks").toObject();
	m_whiteName->setText(state.value("white").toString());
	m_blackName->setText(state.value("black").toString());
	m_clockW = clocks.value("w").toDouble();
	m_clockB = clocks.value("b").toDouble();
	m_turn = state.value("turn").toString(m_turn);
	m_stateAt = QDateTime::currentMSecsSinceEpoch();
	m_whiteClock->setText(formatClock(m_clockW));
	m_blackClock->setText(formatClock(m_clockB));

	m_moves = state.value("count").toInt(m_moves);
	m_offer = state.value("offer").toString();
	const QString status = state.value("status").toString();
	const bool turnWhite = state.value("turn").toString() == "w";
	if (status == "finished")
	{
		m_finished = true;
		const QString result = state.value("result").toString();
		const QString reason = state.value("reason").toString();
		m_status->setText(tr("Finished %1 (%2)").arg(result, reason));
	}
	else
	{
		const QString side = turnWhite ? tr("White") : tr("Black");
		m_status->setText(m_offer.isEmpty()
			? tr("%1 to move").arg(side)
			: tr("%1 to move - draw offered").arg(side));
		if (m_offer == m_ourColor)
			m_status->setText(tr("%1 to move - your draw offer is pending").arg(side));
	}

	if (!m_finished && !m_offer.isEmpty() && m_offer != m_ourColor
	    && m_offer != m_offerPrompted)
	{
		m_offerPrompted = m_offer;
		const auto answer = QMessageBox::question(this, tr("Draw offer"),
			tr("%1 offers a draw. Accept?").arg(m_online != nullptr
				? m_online->opponentName() : tr("Your opponent")),
			QMessageBox::Yes | QMessageBox::No, QMessageBox::Yes);
		if (m_online != nullptr)
			m_online->setDrawAction(answer == QMessageBox::Yes ? "accept" : "decline");
	}
	updateButtons();
}

void TridentGamePanel::onGameOver(const QString& result)
{
	if (m_finished && result.isEmpty())
		return;
	m_finished = true;
	addSystem(tr("Game over: %1").arg(result.isEmpty() ? tr("finished") : result));
	updateButtons();
}

void TridentGamePanel::updateButtons()
{
	if (m_online == nullptr)
	{
		setEnabled(false);
		return;
	}
	const bool live = !m_finished;
	const bool ourOffer = !m_offer.isEmpty() && m_offer == m_ourColor;
	const bool theirOffer = !m_offer.isEmpty() && m_offer != m_ourColor;
	if (theirOffer)
		m_draw->setText(tr("Accept draw"));
	else if (ourOffer)
		m_draw->setText(tr("Draw offered"));
	else
		m_draw->setText(tr("Offer draw"));
	m_draw->setEnabled(live && !ourOffer);
	m_resign->setEnabled(live);
	m_abort->setVisible(m_moves < 2);
	m_abort->setEnabled(live && m_moves < 2);
	m_report->setEnabled(true);
	m_send->setEnabled(live);
	m_input->setEnabled(live);
}

TridentRankingsDialog::TridentRankingsDialog(QWidget* parent)
	: QDialog(parent),
	  m_tc(new QComboBox(this)),
	  m_table(new QTableWidget(this)),
	  m_status(new QLabel(this))
{
	setWindowTitle(tr("Arena leaderboards"));
	resize(660, 520);
	m_tc->addItem(tr("Bullet 1+0"), "bullet");
	m_tc->addItem(tr("Blitz 3+0"), "blitz");
	m_tc->addItem(tr("Classical 40/15"), "classical");
	m_tc->addItem(tr("Teams 2v2"), "team4");

	m_table->setColumnCount(5);
	m_table->setHorizontalHeaderLabels({tr("Rank"), tr("Player"), tr("Rating"),
					    tr("Games"), tr("W / D / L")});
	m_table->horizontalHeader()->setSectionResizeMode(1, QHeaderView::Stretch);
	m_table->setEditTriggers(QAbstractItemView::NoEditTriggers);
	m_table->setSelectionBehavior(QAbstractItemView::SelectRows);
	m_table->verticalHeader()->hide();

	auto refresh = new QPushButton(tr("Refresh"), this);
	auto closeBox = new QDialogButtonBox(QDialogButtonBox::Close, this);
	auto buttons = new QHBoxLayout;
	buttons->addWidget(new QLabel(tr("Time control:"), this));
	buttons->addWidget(m_tc);
	buttons->addWidget(refresh);
	buttons->addStretch();
	buttons->addWidget(closeBox);

	auto layout = new QVBoxLayout(this);
	layout->addWidget(m_status);
	layout->addWidget(m_table);
	layout->addLayout(buttons);

	connect(refresh, &QPushButton::clicked, this, &TridentRankingsDialog::loadArena);
	connect(m_tc, QOverload<int>::of(&QComboBox::currentIndexChanged),
		this, &TridentRankingsDialog::loadArena);
	connect(closeBox, &QDialogButtonBox::rejected, this, &QDialog::reject);

	loadArena();
}

void TridentRankingsDialog::loadArena()
{
	m_table->setRowCount(0);
	m_status->setText(tr("Loading leaderboard..."));
	QUrl url(QString(TRIDENT_ARENA_URL) + "/api/leaderboard");
	QUrlQuery query;
	query.addQueryItem("tc", m_tc->currentData().toString());
	query.addQueryItem("limit", "100");
	url.setQuery(query);
	QNetworkReply* reply = m_net.get(QNetworkRequest(url));
	connect(reply, SIGNAL(finished()), this, SLOT(arenaReply()));
}

void TridentRankingsDialog::arenaReply()
{
	auto reply = qobject_cast<QNetworkReply*>(sender());
	if (reply == nullptr)
		return;
	reply->deleteLater();
	QJsonObject obj = replyJson(reply);
	QString error = errorText(reply, obj);
	if (!error.isEmpty())
	{
		m_status->setText(error);
		return;
	}
	const QJsonArray players = obj.value("players").toArray();
	m_table->setRowCount(players.size());
	for (int i = 0; i < players.size(); ++i)
	{
		const QJsonObject player = players.at(i).toObject();
		auto set = [this, i](int column, const QString& text)
		{
			auto item = new QTableWidgetItem(text);
			if (column != 1)
				item->setTextAlignment(Qt::AlignCenter);
			m_table->setItem(i, column, item);
		};
		set(0, QString::number(i + 1));
		set(1, player.value("name").toString());
		set(2, QString::number(player.value("rating").toInt()));
		set(3, QString::number(player.value("games").toInt()));
		set(4, QString("%1 / %2 / %3")
			.arg(player.value("wins").toInt())
			.arg(player.value("draws").toInt())
			.arg(player.value("losses").toInt()));
	}
	if (players.isEmpty())
		m_status->setText(tr("No rated games in this time control yet. Be the first."));
	else
		m_status->setText(tr("%1 rated players").arg(players.size()));
}

TridentSettingsDialog::TridentSettingsDialog(QWidget* parent)
	: QDialog(parent),
	  m_telemetry(new QCheckBox(tr("Send finished games anonymously"), this)),
	  m_strength(new QSlider(Qt::Horizontal, this)),
	  m_strengthLabel(new QLabel(this))
{
	setWindowTitle(tr("Trident settings"));
	m_telemetry->setChecked(Trident::telemetryEnabled());

	auto layout = new QVBoxLayout(this);

	auto strengthBox = new QGroupBox(tr("Engine strength"), this);
	auto strengthLayout = new QVBoxLayout(strengthBox);
	auto strengthRow = new QHBoxLayout;
	m_strength->setRange(10, 100);
	m_strength->setSingleStep(5);
	m_strength->setPageStep(10);
	m_strength->setValue(Trident::strength());
	m_strengthLabel->setMinimumWidth(150);
	m_strengthLabel->setAlignment(Qt::AlignRight | Qt::AlignVCenter);
	auto updateStrengthLabel = [this](int percent)
	{
		m_strengthLabel->setText(percent >= 100
			? tr("Full strength")
			: tr("%1% strength").arg(percent));
	};
	connect(m_strength, &QSlider::valueChanged, this, updateStrengthLabel);
	updateStrengthLabel(m_strength->value());
	strengthRow->addWidget(m_strength, 1);
	strengthRow->addWidget(m_strengthLabel);
	strengthLayout->addLayout(strengthRow);
	auto strengthNote = new QLabel(tr("This is a handicap, not an Elo rating. Trident has no "
					 "measured rating yet. Lower values make it easier to beat, and the "
					 "setting applies to Trident engines in your next game."), this);
	strengthNote->setWordWrap(true);
	strengthLayout->addWidget(strengthNote);
	layout->addWidget(strengthBox);

	layout->addWidget(m_telemetry);
	auto note = new QLabel(tr("Off by default. When enabled, finished games are sent to the fixed "
				  "address below. No account name, email address or hardware ID is included."), this);
	note->setWordWrap(true);
	layout->addWidget(note);
	auto address = new QLabel(QString("<a href=\"%1\">%1</a>").arg(Trident::telemetryUrl()), this);
	address->setOpenExternalLinks(true);
	address->setTextInteractionFlags(Qt::TextBrowserInteraction);
	layout->addWidget(address);
	auto buttons = new QDialogButtonBox(QDialogButtonBox::Ok | QDialogButtonBox::Cancel, this);
	layout->addWidget(buttons);
	connect(buttons, &QDialogButtonBox::accepted, this, &TridentSettingsDialog::save);
	connect(buttons, &QDialogButtonBox::rejected, this, &QDialog::reject);
}

void TridentSettingsDialog::save()
{
	Trident::setTelemetryEnabled(m_telemetry->isChecked());
	Trident::setStrength(m_strength->value());
	accept();
}

TridentCreditsDialog::TridentCreditsDialog(QWidget* parent)
	: QDialog(parent)
{
	setWindowTitle(tr("Credits"));
	resize(720, 620);
	auto text = new QTextBrowser(this);
	text->setOpenExternalLinks(true);
	text->setHtml(tr(
		"<h2>Cute Chess - Trident Remake</h2>"
		"<p>Trident is by Mark Ivanovskyy and is MIT licensed. This GUI is a modified build of "
		"<b>Cute Chess 1.5.1</b> by Ilari Pihlajisto, Arto Jonsson and contributors, GPL-3.0-or-later. "
		"The complete corresponding source is in <code>gui/cutechess-source</code> and at "
		"<a href=\"" TRIDENT_REPO_URL "\">Trident on GitHub</a>.</p>"
		"<h3>Engines and networks</h3>"
		"<p>Stockfish 19, Reckless, Triumviratus, Berserk, Stormphrax, Obsidian, ShashChess, Cinder, "
		"Tarnished, Quanticade Cronus, Arasan, Raphael, Hobbes, Viridithas, Halogen, Integral, Caissa, "
		"Seer, pawnocchio, Astra, Devre, Clover, Renegade, PZChessBot, Maia 1900, PlentyChess, Coda, "
		"Alexandria, RubiChess, Koivisto, Ethereal and Lc0. Their licenses are listed in ENGINES.md "
		"and THIRD_PARTY.md. The BT4 network is by the Leela Chess Zero project.</p>"
		"<h3>Training data</h3>"
		"<p>Leela Chess Zero T80 data (ODbL/DbCL), the Lichess evaluation and fishnet databases (CC0), "
		"the Stockfish binpack collection (ODbL), and the UHO opening book (CC0). Trident's own "
		"conversions, manifests and evaluation sets are MIT unless the source requires otherwise.</p>"
		"<h3>Tools</h3>"
		"<p>PyTorch, NumPy, python-chess by Niklas Fiekas, Apache Arrow, Zstandard, the Kaggle CLI, "
		"Tomasz Sobczyk's binpack library, Qt 6, and the Cburnett piece set (CC BY-SA 3.0).</p>"
		"<h3>Compute and hosting</h3>"
		"<p>Kaggle for free GPUs and CPUs, GitHub for source and Actions, Hugging Face for datasets, "
		"and Oracle Cloud for the relay server.</p>"
		"<p>Thank you to everyone who released their work freely.</p>"));
	auto closeBox = new QDialogButtonBox(QDialogButtonBox::Close, this);
	connect(closeBox, &QDialogButtonBox::rejected, this, &QDialog::reject);
	auto layout = new QVBoxLayout(this);
	layout->addWidget(text);
	layout->addWidget(closeBox);
}

namespace Trident
{
QString telemetryUrl()
{
	return "http://158.180.55.245:8090/collect";
}

bool telemetryEnabled()
{
	return QSettings().value("trident/telemetry", false).toBool();
}

void setTelemetryEnabled(bool enabled)
{
	QSettings settings;
	settings.setValue("trident/telemetry", enabled);
	if (settings.value("trident/anonymous_id").toString().isEmpty())
		settings.setValue("trident/anonymous_id", QUuid::createUuid().toString(QUuid::WithoutBraces));
}

QString sessionToken()
{
	return QSettings().value("trident/session_token").toString();
}

QString sessionName()
{
	return QSettings().value("trident/session_name").toString();
}

bool loggedIn()
{
	return !sessionToken().isEmpty() && !sessionName().isEmpty();
}

void setSession(const QString& token, const QString& name)
{
	QSettings settings;
	settings.setValue("trident/session_token", token);
	settings.setValue("trident/session_name", name);
}

void clearSession()
{
	QSettings settings;
	settings.remove("trident/session_token");
	settings.remove("trident/session_name");
}

int strength()
{
	QSettings settings;
	if (settings.contains("trident/strength_percent"))
		return qBound(10, settings.value("trident/strength_percent", 100).toInt(), 100);
	if (settings.contains("trident/strength"))
	{
		const int elo = qBound(1320, settings.value("trident/strength").toInt(), 3190);
		return qBound(10, 10 + qRound((elo - 1320) * 90.0 / (3190 - 1320)), 100);
	}
	return 100;
}

void setStrength(int percent)
{
	QSettings().setValue("trident/strength_percent", qBound(10, percent, 100));
	applyStrength();
}

void applyStrength()
{
	auto* app = CuteChessApplication::instance();
	if (app == nullptr || app->engineManager() == nullptr)
		return;
	const int percent = strength();
	const int elo = 1320 + qRound((percent - 10) * (3190 - 1320) / 90.0);
	const int skill = qBound(0, qRound(percent / 5.0), 20);
	QList<EngineConfiguration> engines = app->engineManager()->engines();
	bool changed = false;
	for (EngineConfiguration& engine : engines)
	{
		if (!engine.name().contains("Trident", Qt::CaseInsensitive) &&
		    !engine.name().contains("Trident", Qt::CaseInsensitive))
			continue;
		engine.setOption("UCI_LimitStrength", percent < 100);
		engine.setOption("UCI_Elo", elo);
		engine.setOption("Skill Level", skill);
		changed = true;
	}
	if (changed)
		app->engineManager()->setEngines(engines);
}

void sendGame(const QString& pgn, const QString& result)
{
	if (!telemetryEnabled() || pgn.isEmpty())
		return;
	QString clean;
	const QStringList lines = pgn.split('\n');
	for (const QString& line : lines)
	{
		if (line.startsWith("[White "))
			clean += "[White \"Anonymous\"]\n";
		else if (line.startsWith("[Black "))
			clean += "[Black \"Anonymous\"]\n";
		else if (line.startsWith("[Site "))
			clean += "[Site \"Cute Chess - Trident Remake\"]\n";
		else
			clean += line + "\n";
	}
	QSettings settings;
	QString id = settings.value("trident/anonymous_id").toString();
	if (id.isEmpty())
	{
		id = QUuid::createUuid().toString(QUuid::WithoutBraces);
		settings.setValue("trident/anonymous_id", id);
	}
	QJsonObject body;
	body["pgn"] = clean;
	body["result"] = result;
	body["anonymous_id"] = id;
	body["app"] = "Cute Chess - Trident Remake";
	body["version"] = QCoreApplication::applicationVersion();
	QUrl telemetryAddress(telemetryUrl());
	QNetworkRequest request(telemetryAddress);
	request.setHeader(QNetworkRequest::ContentTypeHeader, "application/json");
	auto net = new QNetworkAccessManager(qApp);
	auto reply = net->post(request, QJsonDocument(body).toJson(QJsonDocument::Compact));
	QObject::connect(reply, &QNetworkReply::finished, net, &QObject::deleteLater);
}
}
