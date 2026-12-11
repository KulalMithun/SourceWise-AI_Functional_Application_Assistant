"""Database seed script creating demo users, project mappings, and fixture projects."""

import asyncio

from sqlalchemy import select

from app.core.config import get_settings
from app.core.security import hash_password
from app.db.models import Organization, Project, ProjectMember, User
from app.db.session import dispose_db_engine, init_db_engine


async def seed_database() -> None:
    """Create the initial production admin and optional demo accounts.

    Production admin credentials come from ADMIN_EMAIL and ADMIN_PASSWORD.
    """
    settings = get_settings()
    has_prod_admin = bool(settings.admin_email.strip() and settings.admin_password.strip())
    if not has_prod_admin and not settings.allow_demo_accounts:
        return
    factory = init_db_engine(settings)

    async with factory() as db:
        if has_prod_admin:
            org_slug = settings.default_org_slug.strip() or "default"
            prod_org = (
                await db.execute(select(Organization).where(Organization.slug == org_slug))
            ).scalar_one_or_none()
            if prod_org is None:
                prod_org = Organization(
                    name=settings.default_org_name.strip() or "SourceWise",
                    slug=org_slug,
                )
                db.add(prod_org)
                await db.flush()

            admin_email = settings.admin_email.strip().lower()
            existing_admin = (
                await db.execute(select(User).where(User.email == admin_email))
            ).scalar_one_or_none()
            if existing_admin is None:
                db.add(
                    User(
                        organization_id=prod_org.id,
                        email=admin_email,
                        full_name=settings.admin_full_name.strip() or "Workspace Admin",
                        password_hash=hash_password(settings.admin_password),
                        role="admin",
                        is_active=True,
                    )
                )
                await db.flush()
            await db.commit()

        if not settings.allow_demo_accounts:
            await dispose_db_engine()
            return
        org = (
            await db.execute(select(Organization).where(Organization.slug == "northstar-demo"))
        ).scalar_one_or_none()
        if org is None:
            org = Organization(name="Northstar Enterprise", slug="northstar-demo")
            db.add(org)
            await db.flush()

        users_spec = [
            ("admin@sourcewise.dev", "Alex Morgan (Admin)", "admin", "AdminPassw0rd!"),
            ("usera@sourcewise.dev", "Priya Nair (PM - ERP)", "member", "MemberAPass0rd!"),
            ("userb@sourcewise.dev", "Daniel Cho (BA - Billing)", "member", "MemberBPass0rd!"),
            (settings.demo_readonly_email, "Demo PM (Read-Only)", "viewer", "DemoReadOnly1!"),
        ]
        users_by_email: dict[str, User] = {}
        for email, full_name, role, raw_pw in users_spec:
            existing = (
                await db.execute(select(User).where(User.email == email))
            ).scalar_one_or_none()
            if existing is None:
                existing = User(
                    organization_id=org.id,
                    email=email,
                    full_name=full_name,
                    password_hash=hash_password(raw_pw),
                    role=role,
                    is_active=True,
                )
                db.add(existing)
                await db.flush()
            users_by_email[email] = existing

        projects_spec = [
            (
                "Northstar ERP (Sample)",
                "northstar-erp",
                "github",
                "fixture://erp_sample",
                "main",
            ),
            (
                "Billing Portal (Reference)",
                "billing-portal",
                "gitlab",
                "fixture://erp_sample",
                "main",
            ),
        ]
        projects_by_slug: dict[str, Project] = {}
        for name, slug, provider, repo_url, branch in projects_spec:
            proj = (
                await db.execute(
                    select(Project).where(Project.organization_id == org.id, Project.slug == slug)
                )
            ).scalar_one_or_none()
            if proj is None:
                proj = Project(
                    organization_id=org.id,
                    name=name,
                    slug=slug,
                    provider=provider,
                    repo_url=repo_url,
                    default_branch=branch,
                    status="pending",
                )
                db.add(proj)
                await db.flush()
            projects_by_slug[slug] = proj

        # Strict tenant access demonstration: User A -> Project A only; User B -> Project B only
        assignments = [
            (projects_by_slug["northstar-erp"].id, users_by_email["usera@sourcewise.dev"].id),
            (projects_by_slug["northstar-erp"].id, users_by_email[settings.demo_readonly_email].id),
            (projects_by_slug["billing-portal"].id, users_by_email["userb@sourcewise.dev"].id),
        ]
        admin_id = users_by_email["admin@sourcewise.dev"].id
        for proj_id, uid in assignments:
            exists = (
                await db.execute(
                    select(ProjectMember).where(
                        ProjectMember.project_id == proj_id, ProjectMember.user_id == uid
                    )
                )
            ).scalar_one_or_none()
            if exists is None:
                db.add(
                    ProjectMember(
                        project_id=proj_id,
                        user_id=uid,
                        granted_by_user_id=admin_id,
                    )
                )

        await db.commit()

    await dispose_db_engine()


def main() -> None:
    asyncio.run(seed_database())


if __name__ == "__main__":
    main()
