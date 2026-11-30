"""모든 ORM 모델의 부모 클래스. Alembic이 이 metadata를 보고 마이그레이션을 만든다."""
from sqlalchemy import MetaData
from sqlalchemy.orm import DeclarativeBase

# 제약 조건 이름 규칙을 고정해 두면 마이그레이션에서 이름이 매번 같게 생성된다
NAMING = {
    "ix": "ix_%(column_0_label)s",
    "uq": "uq_%(table_name)s_%(column_0_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=NAMING)
