# Three-node Galera configuration

Use three Ubuntu EC2 instances with MariaDB 11.8 and the Galera provider installed. Substitute each instance's private IP below. Allow TCP 3306, 4567, 4568, and 4444 and UDP 4567 between the cluster's security group members. Restrict application access to trusted hosts.

Configure each node in `/etc/mysql/mariadb.conf.d/50-server.cnf`:

```ini
[mariadbd]
bind-address=0.0.0.0
binlog_format=ROW
default_storage_engine=InnoDB
innodb_autoinc_lock_mode=2
wsrep_on=ON
wsrep_provider=/usr/lib/galera/libgalera_smm.so
wsrep_cluster_name=aethermart_nexus_cluster
wsrep_cluster_address=gcomm://<NODE_1_PRIVATE_IP>,<NODE_2_PRIVATE_IP>,<NODE_3_PRIVATE_IP>
wsrep_node_address=<THIS_NODE_PRIVATE_IP>
wsrep_node_name=<UNIQUE_NODE_NAME>
```

For a new, empty cluster, bootstrap node 1 with `sudo galera_new_cluster`, then run `sudo systemctl start mariadb` on nodes 2 and 3. Do not bootstrap an existing cluster without following Galera recovery procedures.

Run `sql/cluster_health.sql` on each node. Expect cluster size 3, local state `Synced`, cluster status `Primary`, and readiness `ON`.

For a disposable test, insert a customer with a new ID on one node and read it from the others. Stop one node, check that the remaining cluster stays Primary and accepts a write, restart the stopped node, and verify that the row appears after it rejoins. This verifies the actual cluster you configure; the repository does not contain live AWS access or a recent failover test result.

This configuration does not set up TLS or encryption at rest.
