// SPDX-License-Identifier: GPL-3.0-or-later
// Copyright (C) 2026 Mark Ivanovskyy

#ifndef TRIDENTENGINEINSTALLER_H
#define TRIDENTENGINEINSTALLER_H

#include <QDialog>
#include <QJsonArray>
#include <QJsonObject>
#include <QNetworkAccessManager>
#include <QVector>

class QDragEnterEvent;
class QDropEvent;
class QLabel;
class QNetworkReply;
class QPushButton;
class QTableWidget;

/*!
 * \brief Install engines from the arena catalog, a URL, or a local file.
 *
 * Everything installed is probed over UCI first and only added to the
 * engine list after the user confirms. Engines the catalog does not
 * redistribute (GPL, or binaries we do not mirror) are opened at their
 * upstream page instead of being downloaded here.
 */
class TridentEngineInstaller : public QDialog
{
	Q_OBJECT

	public:
		explicit TridentEngineInstaller(QWidget* parent = nullptr);

	protected:
		void dragEnterEvent(QDragEnterEvent* event) override;
		void dropEvent(QDropEvent* event) override;

	private slots:
		void loadCatalog();
		void catalogReply();
		void installSelected();
		void openPage();
		void addFromFile();
		void addFromUrl();
		void downloadProgress(qint64 received, qint64 total);
		void downloadFinished();

	private:
		struct Entry
		{
			QJsonObject data;
			QString id;
			QString name;
			QString url;
			QString sha256;
			bool available;
			bool redistributable;
		};

		void populate(const QJsonArray& engines);
		void startDownload(const QString& url, const QString& name,
				   const QString& sha256);
		void installPath(const QString& path, const QString& suggestedName);
		bool probe(const QString& path, QString& name, QString& details);
		void addToManager(const QString& name, const QString& path);
		QString enginesDir() const;

		QNetworkAccessManager m_net;
		QTableWidget* m_table;
		QLabel* m_status;
		QPushButton* m_install;
		QPushButton* m_page;
		QPushButton* m_file;
		QPushButton* m_url;
		QVector<Entry> m_entries;
		QNetworkReply* m_download;
		QString m_downloadPath;
		QString m_downloadName;
		QString m_downloadSha;
	};

#endif // TRIDENTENGINEINSTALLER_H
