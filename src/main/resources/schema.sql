create table if not exists workspace(id int primary key, definition text not null);
insert into workspace values (1,'CREATE VIEW clean_orders AS SELECT * FROM raw.orders;
CREATE VIEW revenue AS SELECT * FROM clean_orders;
CREATE VIEW dispatch AS SELECT * FROM clean_orders;
CREATE VIEW weekly_report AS SELECT * FROM revenue;
CREATE VIEW staff AS SELECT * FROM raw.people;') on conflict do nothing;
create table if not exists jobs(name text primary key,interval_s int not null check(interval_s>=5),created timestamptz default now());
create table if not exists events(id bigserial primary key,job text references jobs(name),event_key text not null,
status text not null,duration_ms bigint not null,note text,received timestamptz default clock_timestamp(),
flagged boolean not null,score double precision,unique(job,event_key));
create index if not exists history on events(job,id desc);
create table if not exists shop_demo (
 id bigserial primary key, started timestamptz default clock_timestamp(), speed int not null,
 state text not null default 'Running', repeat_demo boolean not null, step int not null default -1,
 finished timestamptz, stock int, revenue int, report text
);
create unique index if not exists single_demo on shop_demo(state) where state='Running';
create table if not exists shop_raw (
 demo bigint references shop_demo(id), order_id int, amount int not null check(amount>0),
 primary key(demo,order_id)
);
create table if not exists shop_clean (like shop_raw including all);
create table if not exists shop_events (
 id bigserial primary key, demo bigint references shop_demo(id), job int not null,
 tick int not null, at_time timestamptz default clock_timestamp(), ms int not null,
 status text not null, detail text not null, transition text not null,
 unique(demo,job,tick)
);
create index if not exists shop_history on shop_events(demo,id desc);
