import os,tempfile
os.environ['TESTING']='1'
os.environ['DATABASE_URL']='sqlite:///'+tempfile.mktemp(suffix='.db')
import pytest
from common.db import Base,engine,Session
from services.models import User,RoleGuard,File

@pytest.fixture(autouse=True)
def db():
    Base.metadata.drop_all(engine);Base.metadata.create_all(engine)
    with Session.begin() as session:
        session.add_all([User(id='user',name='用户'),User(id='other',name='其他用户'),User(id='admin',role='管理员'),User(id='super',role='超级管理员'),RoleGuard(id=1),File(id='image',owner='user',object_key='images/sample.png',mime='image/png',size=20,width=10,height=10)])
    yield
