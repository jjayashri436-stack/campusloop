-- CampusLoop Supabase PostgreSQL Schema
-- Run this SQL once in your Supabase Dashboard -> SQL Editor

create table if not exists public.colleges (
  country text primary key,
  cities jsonb not null default '[]'::jsonb
);

create table if not exists public.students (
  id text primary key,
  name text not null,
  avatar text default '',
  country text default '',
  city text default '',
  college text default '',
  department text default '',
  year text default '',
  bio text default '',
  verified boolean default true,
  rating numeric default 5.0,
  "reviewCount" integer default 0,
  "exchangesCompleted" integer default 0,
  "skillsTaught" jsonb not null default '[]'::jsonb,
  "skillsLearning" jsonb not null default '[]'::jsonb,
  badge text default 'Verified Student',
  "isCurrentUser" boolean default false
);

create table if not exists public.skills (
  id text primary key,
  "studentId" text not null,
  "studentName" text not null,
  "studentAvatar" text default '',
  college text default '',
  city text default '',
  country text default '',
  title text not null,
  category text not null,
  level text default 'Intermediate',
  mode text default 'Both (Online & Campus)',
  duration text default '45 mins / session',
  rating numeric default 5.0,
  "reviewCount" integer default 1,
  description text default '',
  topics jsonb not null default '[]'::jsonb,
  prerequisites text default 'None',
  availability text default 'Flexible',
  featured boolean default false,
  "createdAt" text default ''
);

create table if not exists public.requests (
  id text primary key,
  "senderId" text not null,
  "senderName" text not null,
  "senderAvatar" text default '',
  "senderCollege" text default '',
  "senderDepartment" text default '',
  "receiverId" text not null,
  "receiverName" text not null,
  "skillId" text,
  "skillTitle" text not null,
  goal text not null,
  "preferredTime" text default '',
  status text default 'Pending',
  message text default '',
  "exchangeOffer" text default '',
  "createdAt" text default '',
  "exchangeLink" text default ''
);

-- Enable Row Level Security (RLS) with open policies for CampusLoop public/demo access
alter table public.colleges enable row level security;
alter table public.students enable row level security;
alter table public.skills enable row level security;
alter table public.requests enable row level security;

drop policy if exists "Allow public access on colleges" on public.colleges;
create policy "Allow public access on colleges"
  on public.colleges for all to anon, authenticated
  using (true) with check (true);

drop policy if exists "Allow public access on students" on public.students;
create policy "Allow public access on students"
  on public.students for all to anon, authenticated
  using (true) with check (true);

drop policy if exists "Allow public access on skills" on public.skills;
create policy "Allow public access on skills"
  on public.skills for all to anon, authenticated
  using (true) with check (true);

drop policy if exists "Allow public access on requests" on public.requests;
create policy "Allow public access on requests"
  on public.requests for all to anon, authenticated
  using (true) with check (true);
