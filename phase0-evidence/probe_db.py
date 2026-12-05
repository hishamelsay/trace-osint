"""Phase 0 probe: async SQLite via SQLAlchemy 2.x + aiosqlite, FK, persistence across sessions."""
import asyncio, datetime as dt
from sqlalchemy import (create_engine, String, ForeignKey, DateTime, select, func)
from sqlalchemy.orm import (DeclarativeBase, Mapped, mapped_column, relationship, selectinload)
from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker

class Base(DeclarativeBase): pass
class Investigation(Base):
    __tablename__ = "investigations"
    id: Mapped[int] = mapped_column(primary_key=True)
    target: Mapped[str] = mapped_column(String(120), index=True)
    status: Mapped[str] = mapped_column(String(20), default="pending")
    created_at: Mapped[dt.datetime] = mapped_column(DateTime, default=dt.datetime.utcnow)
    findings: Mapped[list["Finding"]] = relationship(back_populates="inv", cascade="all, delete-orphan")
class Finding(Base):
    __tablename__ = "findings"
    id: Mapped[int] = mapped_column(primary_key=True)
    inv_id: Mapped[int] = mapped_column(ForeignKey("investigations.id", ondelete="CASCADE"))
    source: Mapped[str] = mapped_column(String(60))
    status: Mapped[str] = mapped_column(String(20))
    inv: Mapped[Investigation] = relationship(back_populates="findings")

async def main():
    engine = create_async_engine("sqlite+aiosqlite:///./probe.db")
    async with engine.begin() as c:
        await c.run_sync(Base.metadata.drop_all)
        await c.run_sync(Base.metadata.create_all)
    S = async_sessionmaker(engine, expire_on_commit=False)
    async with S() as s:
        inv = Investigation(target="torvalds", status="completed",
                            findings=[Finding(source="GitHub", status="FOUND"),
                                      Finding(source="Instagram", status="UNKNOWN")])
        s.add(inv); await s.commit(); iid = inv.id
    async with S() as s:
        n = await s.scalar(select(func.count()).select_from(Finding))
        got = await s.scalar(select(Investigation).options(selectinload(Investigation.findings)).where(Investigation.id == iid))
        print(f"async sqlite ok: investigation #{got.id} target={got.target} findings_in_db={n} statuses={[f.status for f in got.findings]}")
    await engine.dispose()

asyncio.run(main())
