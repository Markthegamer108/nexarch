// SPDX-License-Identifier: GPL-3.0-or-later
// Copyright (C) 2026 Mark Ivanovskyy

#include "tridentengineinstaller.h"
#include "cutechessapp.h"

#include <QCryptographicHash>
#include <QDesktopServices>
#include <QDir>
#include <QDragEnterEvent>
#include <QDropEvent>
#include <QElapsedTimer>
#include <QFile>
#include <QFileDialog>
#include <QFileInfo>
#include <QHBoxLayout>
#include <QHeaderView>
#include <QInputDialog>
#include <QJsonDocument>
#include <QLabel>
#include <QMessageBox>
#include <QMimeData>
#include <QNetworkReply>
#include <QProcess>
#include <QPushButton>
#include <QRegularExpression>
#include <QSet>
#include <QTableWidget>
#include <QUrl>
#include <QVBoxLayout>

#include <engineconfiguration.h>
#include <enginemanager.h>

#include "trident.h"

namespace
{
QString replyError(QNetworkReply* reply)
{
	if (reply->error() != QNetworkReply::NoError)
		return reply->errorString();
	return QString();
}
}

TridentEngineInstaller::TridentEngineInstaller(QWidget* parent)
	: QDialog(parent),
	  m_table(new QTableWidget(this)),
	  m_status(new QLabel(this)),
	  m_install(new QPushButton(tr("Install"), this)),
	  m_page(new QPushButton(tr("Open page"), this)),
	  m_file(new QPushButton(tr("Add from file..."), this)),
	  m_url(new QPushButton(tr("Add from URL..."), this)),
	  m_download(nullptr)
{
	setWindowTitle(tr("Install engines"));
	resize(760, 460);
	setAcceptDrops(true);

	m_table->setColumnCount(5);
	m_table->setHorizontalHeaderLabels(
		{ tr("Engine"), tr("Version"), tr("Author"), tr("License"), tr("Status") });
	m_table->horizontalHeader()->setSectionResizeMode(0, QHeaderView::ResizeToContents);
	m_table->horizontalHeader()->setSectionResizeMode(1, QHeaderView::ResizeToContents);
	m_table->horizontalHeader()->setSectionResizeMode(2, QHeaderView::Stretch);
	m_table->horizontalHeader()->setSectionResizeMode(3, QHeaderView::ResizeToContents);
	m_table->horizontalHeader()->setSectionResizeMode(4, QHeaderView::ResizeToContents);
	m_table->verticalHeader()->hide();
	m_table->setSelectionBehavior(QAbstractItemView::SelectRows);
	m_table->setSelectionMode(QAbstractItemView::SingleSelection);
	m_table->setEditTriggers(QAbstractItemView::NoEditTriggers);

	m_status->setWordWrap(true);
	m_status->setText(tr("Drag an engine executable here, paste a download URL, "
			     "or install one from the catalog below."));

	auto buttons = new QHBoxLayout;
	buttons->addWidget(m_install);
	buttons->addWidget(m_page);
	buttons->addStretch(1);
	buttons->addWidget(m_file);
	buttons->addWidget(m_url);

	auto layout = new QVBoxLayout(this);
	layout->addWidget(m_table, 1);
	layout->addWidget(m_status);
	layout->addLayout(buttons);

	connect(m_table, &QTableWidget::itemSelectionChanged,
		this, [this]()
		{
			const int row = m_table->currentRow();
			const bool ok = row >= 0 && row < m_entries.size();
			const Entry entry = ok ? m_entries.at(row) : Entry();
			m_install->setEnabled(ok && entry.available);
			m_page->setEnabled(ok && !entry.url.isEmpty());
		});
	connect(m_install, &QPushButton::clicked, this,
		&TridentEngineInstaller::installSelected);
	connect(m_page, &QPushButton::clicked, this,
		&TridentEngineInstaller::openPage);
	connect(m_file, &QPushButton::clicked, this,
		&TridentEngineInstaller::addFromFile);
	connect(m_url, &QPushButton::clicked, this,
		&TridentEngineInstaller::addFromUrl);
	connect(&m_net, &QNetworkAccessManager::finished, this,
		&TridentEngineInstaller::catalogReply);

	m_install->setEnabled(false);
	m_page->setEnabled(false);
	loadCatalog();
}

void TridentEngineInstaller::loadCatalog()
{
	m_status->setText(tr("Loading the engine catalog from the arena..."));
	QNetworkRequest req(QUrl(QStringLiteral(TRIDENT_ARENA_URL) + "/api/catalog"));
	req.setHeader(QNetworkRequest::ContentTypeHeader, "application/json");
	m_net.get(req);
}

void TridentEngineInstaller::catalogReply()
{
	// The same manager is used for catalog and downloads; ignore download
	// replies here, downloadFinished() owns those.
	auto reply = qobject_cast<QNetworkReply*>(sender());
	if (reply == nullptr)
		return;
	if (reply == m_download)
		return;
	reply->deleteLater();
	const QByteArray data = reply->readAll();
	QJsonParseError error;
	const QJsonDocument doc = QJsonDocument::fromJson(data, &error);
	if (error.error != QJsonParseError::NoError || !doc.isObject())
	{
		m_status->setText(tr("The catalog could not be read: %1")
			.arg(reply->errorString()));
		return;
	}
	populate(doc.object().value("engines").toArray());
}

void TridentEngineInstaller::populate(const QJsonArray& engines)
{
	m_entries.clear();
	m_table->setRowCount(0);
	for (const QJsonValue& value : engines)
	{
		const QJsonObject data = value.toObject();
		Entry entry;
		entry.data = data;
		entry.id = data.value("id").toString();
		entry.name = data.value("name").toString(entry.id);
		entry.url = data.value("url").toString();
		entry.sha256 = data.value("sha256").toString();
		entry.available = data.value("available").toBool(true)
			&& !entry.url.isEmpty()
			&& data.value("redistribute").toBool(true);
		entry.redistributable = data.value("redistribute").toBool(true);
		m_entries.append(entry);

		const int row = m_table->rowCount();
		m_table->insertRow(row);
		auto item = [](const QString& text)
		{
			auto it = new QTableWidgetItem(text);
			it->setToolTip(text);
			return it;
		};
		m_table->setItem(row, 0, item(entry.name));
		m_table->setItem(row, 1, item(data.value("version").toString()));
		m_table->setItem(row, 2, item(data.value("author").toString()));
		m_table->setItem(row, 3, item(data.value("license").toString()));
		QString status = entry.available ? tr("Available")
			: (entry.redistributable ? tr("Not available yet")
						 : tr("Opens upstream page"));
		if (!data.value("note").toString().isEmpty())
			status += QStringLiteral(" - ") + data.value("note").toString();
		m_table->setItem(row, 4, item(status));
	}
	m_status->setText(engines.isEmpty()
		? tr("The catalog is empty for now. You can still add an engine from a file or URL.")
		: tr("%1 engines in the catalog. Install one, or add your own below.")
			.arg(engines.size()));
}

void TridentEngineInstaller::installSelected()
{
	const int row = m_table->currentRow();
	if (row < 0 || row >= m_entries.size())
		return;
	const Entry entry = m_entries.at(row);
	if (!entry.available || entry.url.isEmpty())
	{
		QDesktopServices::openUrl(QUrl(entry.url));
		return;
	}
	startDownload(entry.url, entry.name, entry.sha256);
}

void TridentEngineInstaller::openPage()
{
	const int row = m_table->currentRow();
	if (row < 0 || row >= m_entries.size())
		return;
	const Entry entry = m_entries.at(row);
	if (!entry.url.isEmpty())
		QDesktopServices::openUrl(QUrl(entry.url));
}

void TridentEngineInstaller::addFromFile()
{
	const QString path = QFileDialog::getOpenFileName(this,
		tr("Choose an engine executable"));
	if (path.isEmpty())
		return;
	installPath(path, QFileInfo(path).completeBaseName());
}

void TridentEngineInstaller::addFromUrl()
{
	bool ok = false;
	const QString url = QInputDialog::getText(this, tr("Add engine from URL"),
		tr("Download URL of the engine binary:"), QLineEdit::Normal,
		QString(), &ok).trimmed();
	if (!ok || url.isEmpty())
		return;
	QString name = QUrl(url).fileName();
	if (name.isEmpty())
		name = tr("Engine");
	startDownload(url, name, QString());
}

void TridentEngineInstaller::startDownload(const QString& url,
					   const QString& name,
					   const QString& sha256)
{
	if (m_download != nullptr)
		return;
	m_downloadName = name;
	m_downloadSha = sha256;
	const QDir dir(enginesDir());
	dir.mkpath(QStringLiteral("."));
	QString file = name;
	file.replace(QRegularExpression(QStringLiteral("[^A-Za-z0-9._-]")),
		     QStringLiteral("_"));
	if (file.isEmpty())
		file = QStringLiteral("engine");
	m_downloadPath = dir.filePath(file);

	QNetworkRequest req{ QUrl(url) };
	req.setAttribute(QNetworkRequest::RedirectPolicyAttribute,
			 QNetworkRequest::NoLessSafeRedirectPolicy);
	m_download = m_net.get(req);
	connect(m_download, &QNetworkReply::downloadProgress,
		this, &TridentEngineInstaller::downloadProgress);
	connect(m_download, &QNetworkReply::finished,
		this, &TridentEngineInstaller::downloadFinished);
	m_status->setText(tr("Downloading %1...").arg(name));
}

void TridentEngineInstaller::downloadProgress(qint64 received, qint64 total)
{
	if (total > 0)
		m_status->setText(tr("Downloading %1: %2 of %3 KB")
			.arg(m_downloadName)
			.arg(received / 1024)
			.arg(total / 1024));
	else
		m_status->setText(tr("Downloading %1: %2 KB")
			.arg(m_downloadName).arg(received / 1024));
}

void TridentEngineInstaller::downloadFinished()
{
	auto reply = m_download;
	if (reply == nullptr)
		return;
	m_download = nullptr;
	reply->deleteLater();
	const QString error = replyError(reply);
	if (!error.isEmpty())
	{
		m_status->setText(tr("Download failed: %1").arg(error));
		return;
	}
	const QByteArray data = reply->readAll();
	if (data.isEmpty())
	{
		m_status->setText(tr("Download failed: the file was empty."));
		return;
	}
	if (!m_downloadSha.isEmpty())
	{
		const QString digest = QString::fromLatin1(
			QCryptographicHash::hash(data, QCryptographicHash::Sha256).toHex());
		if (digest.compare(m_downloadSha, Qt::CaseInsensitive) != 0)
		{
			m_status->setText(tr("Checksum mismatch: the download was discarded. "
					     "Expected %1, got %2.")
				.arg(m_downloadSha.left(16), digest.left(16)));
			return;
		}
	}
	QFile file(m_downloadPath);
	if (!file.open(QIODevice::WriteOnly))
	{
		m_status->setText(tr("Could not write %1: %2")
			.arg(m_downloadPath, file.errorString()));
		return;
	}
	file.write(data);
	file.close();
	file.setPermissions(QFileDevice::ReadOwner | QFileDevice::WriteOwner
			    | QFileDevice::ExeOwner | QFileDevice::ReadGroup
			    | QFileDevice::ExeGroup | QFileDevice::ReadOther
			    | QFileDevice::ExeOther);
	m_status->setText(tr("Downloaded %1, probing it over UCI...").arg(m_downloadName));
	installPath(m_downloadPath, m_downloadName);
}

void TridentEngineInstaller::installPath(const QString& path,
					 const QString& suggestedName)
{
	QFileInfo info(path);
	if (!info.exists() || !info.isFile())
	{
		m_status->setText(tr("%1 is not a file.").arg(path));
		return;
	}
	if (!info.isExecutable())
	{
		QFile file(path);
		file.setPermissions(file.permissions() | QFileDevice::ExeOwner);
	}
	m_status->setText(tr("Probing %1 over UCI...").arg(info.fileName()));
	m_status->repaint();

	QString detected;
	QString details;
	if (!probe(path, detected, details))
	{
		QMessageBox::warning(this, tr("Not a UCI engine"),
			tr("%1 did not answer the UCI handshake, so it was not added.\n\n%2")
			.arg(info.fileName(), details));
		m_status->setText(tr("%1 was not added.").arg(info.fileName()));
		return;
	}
	if (detected.isEmpty())
		detected = suggestedName;
	if (detected.isEmpty())
		detected = info.completeBaseName();

	const auto answer = QMessageBox::question(this, tr("Add this engine?"),
		tr("Detected engine: %1\nCommand: %2\n\nAdd it to the engine list? "
		   "It will be available immediately, without restarting.")
			.arg(detected, path),
		QMessageBox::Yes | QMessageBox::No, QMessageBox::Yes);
	if (answer != QMessageBox::Yes)
	{
		m_status->setText(tr("%1 was not added.").arg(detected));
		return;
	}
	addToManager(detected, path);
	m_status->setText(tr("Added %1. It is ready to use.").arg(detected));
}

bool TridentEngineInstaller::probe(const QString& path, QString& name, QString& details)
{
	QProcess process;
	process.setProgram(path);
	process.setProcessChannelMode(QProcess::SeparateChannels);
	process.start();
	if (!process.waitForStarted(5000))
	{
		details = process.errorString();
		return false;
	}
	process.write("uci\n");
	process.waitForBytesWritten(1000);

	QByteArray output;
	bool ok = false;
	QElapsedTimer timer;
	timer.start();
	while (timer.elapsed() < 8000)
	{
		if (process.state() == QProcess::NotRunning)
			break;
		if (process.waitForReadyRead(200))
			output += process.readAllStandardOutput();
		if (output.contains("uciok"))
		{
			ok = true;
			break;
		}
	}
	process.write("quit\n");
	process.waitForFinished(1500);
	if (!ok)
	{
		details = tr("No 'uciok' within 8 seconds.");
		return false;
	}
	for (const QByteArray& line : output.split('\n'))
	{
		const QByteArray trimmed = line.trimmed();
		if (trimmed.startsWith("id name "))
		{
			name = QString::fromUtf8(trimmed.mid(8)).trimmed();
			break;
		}
	}
	details = QString::fromUtf8(output.left(400));
	return true;
}

void TridentEngineInstaller::addToManager(const QString& name, const QString& path)
{
	auto app = CuteChessApplication::instance();
	auto manager = app->engineManager();
	if (manager == nullptr)
		return;
	const QSet<QString> used = manager->engineNames();
	QString unique = name;
	int suffix = 2;
	while (used.contains(unique))
		unique = QStringLiteral("%1 (%2)").arg(name).arg(suffix++);

	EngineConfiguration config(unique, path, QStringLiteral("uci"));
	manager->addEngine(config);
	manager->saveEngines(app->configPath() + QStringLiteral("/engines.json"));
}

QString TridentEngineInstaller::enginesDir() const
{
	return CuteChessApplication::instance()->configPath()
		+ QStringLiteral("/engines");
}

void TridentEngineInstaller::dragEnterEvent(QDragEnterEvent* event)
{
	if (event->mimeData()->hasUrls())
		event->acceptProposedAction();
}

void TridentEngineInstaller::dropEvent(QDropEvent* event)
{
	for (const QUrl& url : event->mimeData()->urls())
	{
		if (url.isLocalFile())
		{
			installPath(url.toLocalFile(), QFileInfo(url.toLocalFile()).completeBaseName());
			event->acceptProposedAction();
			return;
		}
		if (url.scheme().startsWith("http"))
		{
			QString name = url.fileName();
			if (name.isEmpty())
				name = tr("Engine");
			startDownload(url.toString(), name, QString());
			event->acceptProposedAction();
			return;
		}
	}
}
