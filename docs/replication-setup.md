# Primary-replica configuration

This topology is an alternative to the Galera configuration. Use one MariaDB primary and two replicas with unique `server_id` values 1, 2, and 3. Enable `log_bin` and `binlog_format=ROW` on the primary and set `read_only=1` on replicas. Allow port 3306 only between the required trusted hosts.

Create a replication user on the primary using your own password and grant `REPLICATION SLAVE`. Capture `SHOW MASTER STATUS` and provision a consistent snapshot before starting replication on replicas.

On each replica, configure `CHANGE MASTER TO` with the primary's private address, replication username/password, and the log file and position corresponding to that snapshot. Then run `START SLAVE` and check `SHOW SLAVE STATUS\G`. Both IO and SQL threads should be running without errors.

Use `sql/checks/replication.sql` in disposable databases to verify insert/update/delete propagation. This guide provides the configuration workflow; it is not an automated cluster provisioner.
