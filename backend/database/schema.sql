
-- users table 
CREATE TABLE users(id int generated always as identity  primary key,
                name varchar(100) not null, email varchar(100) unique not null,
                password varchar(255) not null, created_at timestamp default current_timestamp,
                google_access_token text,
                google_refresh_token text,
                google_token_expiry timestamp,
                mcp_servers jsonb default '[]'::jsonb);

-- users conversation memory 
CREATE TABLE memories(id int generated always as identity  primary key,
                user_id int not null references users(id),
                category varchar(100) not null,
                memory_key varchar(100) not null,
                value text not null,
                created_at timestamp default current_timestamp,
                updated_at timestamp default current_timestamp);
                
-- chat table
CREATE TABLE chats(id int generated always as identity  primary key,
                user_id int not null references users(id),
                title text not null,
                created_at timestamp default current_timestamp);

-- messages table
CREATE TABLE messages(id int generated always as identity  primary key,
                chat_id int not null references chats(id),
                role varchar(20) not null,
                content text not null,
                created_at timestamp default current_timestamp);
